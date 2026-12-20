"""HTTP + browser probe, сверка PostgreSQL, SMTP и контрольного ящика."""
import email
import hmac
import imaplib
import json
import os
import ssl
import threading
import time
from email.utils import getaddresses
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from core import COOKIE, mail_matches, new_marker, validate_callback
from db import Store


class ProbeFailure(Exception):
    def __init__(self, stage):
        super().__init__(stage)
        self.stage=stage


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*_args,**_kw):
        return None


def origin(url):
    p=urlsplit(url)
    if p.scheme not in ("http","https") or not p.hostname or p.username or p.password:
        raise ValueError("Invalid origin")
    return p.scheme,p.hostname,p.port or (443 if p.scheme=="https" else 80)


def wait_until(predicate, seconds, stage, interval=1, clock=time.monotonic, sleep=time.sleep):
    end=clock()+seconds
    while True:
        try:
            value=predicate()
            if value is not None and value is not False:return value
        except ProbeFailure:raise
        except Exception:pass
        if clock()>=end:raise ProbeFailure(stage)
        sleep(interval)


def verify_delivery(backend, ident, mode):
    row=wait_until(lambda:backend.row(ident),backend.db_timeout,"db_missing",backend.interval)
    if row["mode"]!=mode:raise ProbeFailure("db_mode_mismatch")
    def smtp_result():
        current=backend.row(ident)
        return current["smtp_code"] if current is not None and current["smtp_code"] is not None else None
    code=wait_until(smtp_result,backend.smtp_timeout,"smtp_timeout",backend.interval)
    if code!=250:raise ProbeFailure("smtp_rejected")
    wait_until(lambda:backend.inbox(ident),backend.mail_timeout,"inbox_missing",backend.interval)


def run_probe(mode, backend, secret):
    ident,token=new_marker(secret,mode)
    stage="attempt_storage"
    try:
        backend.create(ident,mode)
        stage="submit_http" if mode=="http" else "browser_click"
        backend.submit(mode,ident,token)
        verify_delivery(backend,ident,mode)
        return {"id":ident,"mode":mode,"ok":True,"stage":"complete"}
    except ProbeFailure as exc:stage=exc.stage
    except Exception:pass
    # Если обработчик уже записал результат SMTP, уточняем причину HTTP-ошибки.
    if stage in ("submit_http", "browser_click"):
        try:
            row=backend.row(ident)
            if row and row.get("mode")==mode and row.get("smtp_code") is not None and row["smtp_code"]!=250:
                stage="smtp_rejected"
        except Exception:pass
    return {"id":ident,"mode":mode,"ok":False,"stage":stage}


def run_all(backend,secret,notify):
    results=[]
    for mode in ("http","browser"):
        result=run_probe(mode,backend,secret)
        if not result["ok"]:
            try:result["alert_sent"]=bool(notify(result))
            except Exception:result["alert_sent"]=False
        results.append(result)
    return {"ok":all(r["ok"] for r in results),"results":results}


class Backend:
    def __init__(self,store):
        self.store=store
        self.form_url=os.getenv("FORM_URL","http://site:8080/")
        self.post_url=os.getenv("FORM_POST_URL",urljoin(self.form_url,"/form"))
        if origin(self.form_url)!=origin(self.post_url):raise ValueError("Form and submit URL must share origin")
        self.recipient=os.environ["TEST_MAIL_TO"]
        self.db_timeout=int(os.getenv("DB_TIMEOUT","20"))
        self.smtp_timeout=int(os.getenv("SMTP_TIMEOUT","20"))
        self.mail_timeout=int(os.getenv("MAIL_TIMEOUT","40"))
        self.interval=1
    def create(self,ident,mode):self.store.create_attempt(ident,mode)
    def row(self,ident):return self.store.get_test(ident)

    def submit(self,mode,ident,token):
        if mode=="http":
            body=urlencode({"name":"Control","phone":"0000000000","canary_id":ident}).encode()
            req=Request(self.post_url,body,{"Content-Type":"application/x-www-form-urlencoded","Cookie":f"{COOKIE}={token}"})
            try:
                with build_opener(NoRedirect()).open(req,timeout=15) as r:
                    if not 200<=r.status<300:raise ProbeFailure("submit_http")
            except HTTPError as e:
                e.close();raise ProbeFailure("submit_http") from e
            return
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                context=browser.new_context(service_workers="block")
                # Cookie привязана к хосту; чужие origin блокируются до загрузки ресурсов.
                context.add_cookies([{"name":COOKIE,"value":token,"url":urljoin(self.form_url,"/"),
                                      "httpOnly":True,"secure":self.form_url.startswith("https:"),"sameSite":"Strict"}])
                allowed=origin(self.form_url)
                def guard(route):
                    try: same=origin(route.request.url)==allowed
                    except ValueError:same=False
                    if same:route.continue_()
                    else:route.abort()
                context.route("**/*",guard)
                page=context.new_page()
                page.goto(self.form_url,wait_until="domcontentloaded",timeout=15000)
                if origin(page.url)!=allowed:raise ProbeFailure("browser_origin")
                page.locator(os.getenv("NAME_SELECTOR","#name")).fill("Control",timeout=5000)
                page.locator(os.getenv("PHONE_SELECTOR","#phone")).fill("0000000000",timeout=5000)
                with page.expect_response(lambda r:r.url==self.post_url and r.request.method=="POST",timeout=15000) as response:
                    page.locator(os.getenv("SUBMIT_SELECTOR","#send")).click(timeout=5000)
                if not 200<=response.value.status<300:raise ProbeFailure("browser_click")
            finally:browser.close()

    def inbox(self,ident):
        if os.getenv("INBOX_MODE","mailpit")=="imap":
            return self.imap_has(ident)
        # В демо используется реальный SMTP-прием Mailpit; поиск по уникальному ID и адресу.
        query=urlencode({"query":f'subject:"CANARY {ident}"',"limit":50})
        url=os.getenv("MAILPIT_URL","http://mailpit:8025").rstrip("/")+"/api/v1/search?"+query
        with build_opener(NoRedirect()).open(url,timeout=6) as response:
            data=json.load(response)
        return any(mail_matches(row,ident,self.recipient) for row in data.get("messages") or [])

    def imap_has(self,ident):
        with imaplib.IMAP4_SSL(os.environ["IMAP_HOST"],int(os.getenv("IMAP_PORT","993")),ssl_context=ssl.create_default_context(),timeout=8) as client:
            client.login(os.environ["IMAP_USER"],os.environ["IMAP_PASSWORD"])
            if client.select(os.getenv("IMAP_FOLDER","INBOX"),readonly=True)[0]!="OK":return False
            status,data=client.uid("search",None,"HEADER","Subject",f'"CANARY {ident}"')
            if status!="OK":return False
            for uid in data[0].split()[-10:]:
                status,parts=client.uid("fetch",uid,"(BODY.PEEK[HEADER.FIELDS (SUBJECT TO)])")
                if status!="OK":continue
                for part in parts:
                    if isinstance(part,tuple):
                        message=email.message_from_bytes(part[1])
                        to=[addr.casefold() for _,addr in getaddresses(message.get_all("To",[]))]
                        if message.get("Subject")==f"CANARY {ident}" and self.recipient.casefold() in to:return True
            return False


def telegram(result):
    token=os.getenv("TELEGRAM_BOT_TOKEN","");chat=os.getenv("TELEGRAM_CHAT_ID","")
    if not token or not chat:return False
    text=f"Form canary FAIL: {result['mode']} / {result['stage']} / {result['id']}"
    req=Request(f"https://api.telegram.org/bot{token}/sendMessage",
        json.dumps({"chat_id":chat,"text":text}).encode(),{"Content-Type":"application/json"})
    try:
        with build_opener(NoRedirect()).open(req,timeout=8) as r:return json.load(r).get("ok") is True
    except Exception:return False  # Ошибка не печатается: URL содержит токен.


class Handler(BaseHTTPRequestHandler):
    backend=None;secret="";api_token="";callback_key=""
    lock=threading.Lock()
    def reply(self,status,data):
        raw=json.dumps(data).encode()
        self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        self.reply(200,{"ok":True}) if self.path=="/health" else self.reply(404,{"ok":False})
    def do_POST(self):
        if self.path=="/callback":
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=2048:return self.reply(400,{"ok":False})
                data=json.loads(self.rfile.read(n))
                if not validate_callback(self.callback_key,data):return self.reply(403,{"ok":False})
                accepted=self.backend.store.record_callback(data["id"],data["mode"],data["smtp_code"])
                return self.reply(200 if accepted else 409,{"ok":accepted})
            except (ValueError,TypeError):return self.reply(400,{"ok":False})
            except Exception:return self.reply(503,{"ok":False})
        if self.path!="/run":return self.reply(404,{"ok":False})
        if not hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+self.api_token):return self.reply(401,{"ok":False})
        if not self.lock.acquire(blocking=False):return self.reply(409,{"ok":False,"stage":"already_running"})
        try:
            result=run_all(self.backend,self.secret,telegram)
            self.reply(200 if result["ok"] else 502,result)
        finally:self.lock.release()
    def log_message(self,*_):pass


def main():
    Handler.secret=os.environ["CANARY_SECRET"];Handler.api_token=os.environ["PROBE_API_TOKEN"]
    Handler.callback_key=os.getenv("CALLBACK_SECRET","")
    if min(len(Handler.secret),len(Handler.api_token))<32:raise ValueError("Secrets must be at least 32 characters")
    if Handler.callback_key and len(Handler.callback_key)<32:raise ValueError("CALLBACK_SECRET too short")
    Handler.backend=Backend(Store())
    ThreadingHTTPServer(("0.0.0.0",8081),Handler).serve_forever()

if __name__=="__main__":main()
