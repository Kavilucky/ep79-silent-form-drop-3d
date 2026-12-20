"""Демо сайта: обычная форма и подписанная тестовая сессия через общий обработчик."""
import html
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.policy import SMTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from core import identify
from db import Store


def send_mail(recipient, subject, body, ident=None):
    msg=EmailMessage()
    sender=os.getenv("SMTP_FROM","site@example.invalid")
    msg["From"]=sender;msg["To"]=recipient;msg["Subject"]=subject
    if ident:msg["X-Canary-ID"]=ident
    msg.set_content(body)
    try:
        with smtplib.SMTP(os.getenv("SMTP_HOST","mailpit"),int(os.getenv("SMTP_PORT","1025")),timeout=8) as smtp:
            smtp.ehlo_or_helo_if_needed()
            if os.getenv("SMTP_STARTTLS")=="1":
                smtp.starttls(context=ssl.create_default_context());smtp.ehlo()
            if os.getenv("SMTP_USER"):smtp.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"])
            code,_=smtp.mail(sender)
            if code!=250:return code
            code,_=smtp.rcpt(recipient)
            if code not in (250,251):return code
            code,_=smtp.data(msg.as_bytes(policy=SMTP))
            return int(code)
    except smtplib.SMTPResponseException as exc:
        return int(exc.smtp_code)
    except (OSError,smtplib.SMTPException):
        return 451


class FormService:
    def __init__(self, store, secret, test_recipient, real_recipient, sender=send_mail):
        self.store,self.secret,self.test_recipient,self.real_recipient,self.sender=store,secret,test_recipient,real_recipient,sender

    def submit(self, cookie, fields):
        name=fields.get("name","").strip();phone=fields.get("phone","").strip()
        if not name or not phone or len(name)>100 or len(phone)>40:return 400,"invalid fields"
        try:
            marker=identify(self.secret,cookie,fields.get("canary_id") or None)
        except ValueError:return 403,"invalid canary"
        if marker and not self.store.valid_attempt(*marker):return 403,"unknown canary"
        if marker:
            ident,mode=marker
            if not self.store.insert_test(ident,mode):return 409,"duplicate or expired canary"
            # Контрольная заявка никогда не попадает в реальную таблицу, CRM или рекламные события.
            code=self.sender(self.test_recipient,f"CANARY {ident}","Synthetic form delivery check",ident)
            self.store.update_smtp(ident,code)
            return (200,"accepted") if code==250 else (502,"smtp failed")
        self.store.insert_real(name,phone)
        code=self.sender(self.real_recipient,"Demo form lead","Demo submission")
        return (200,"accepted") if code==250 else (502,"smtp failed")


class Handler(BaseHTTPRequestHandler):
    service=None
    def reply(self,code,body):
        data=body.encode("utf-8")
        self.send_response(code);self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer");self.end_headers();self.wfile.write(data)

    def do_GET(self):
        if urlsplit(self.path).path=="/health":return self.reply(200,"ok")
        if urlsplit(self.path).path!="/":return self.reply(404,"not found")
        try: marker=identify(self.service.secret,self.headers.get("Cookie",""))
        except ValueError:return self.reply(403,"invalid canary")
        if marker and not self.service.store.valid_attempt(*marker):return self.reply(403,"unknown canary")
        hidden=f'<input type="hidden" name="canary_id" value="{html.escape(marker[0])}">' if marker else ""
        # Реальная интеграция должна исключить клиентские пиксели аналитики до рендеринга подписанной сессии.
        self.reply(200,f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Demo form</title>
        <h1>Контактная форма</h1><form action="/form" method="post">{hidden}
        <label>Имя <input required name="name" id="name"></label>
        <label>Телефон <input required name="phone" id="phone"></label>
        <button type="submit" id="send">Отправить</button></form></html>""")

    def do_POST(self):
        if urlsplit(self.path).path!="/form":return self.reply(404,"not found")
        try: size=int(self.headers.get("Content-Length","0"))
        except ValueError:return self.reply(400,"invalid body")
        if not 0<size<=8192:return self.reply(413,"invalid body length")
        fields={k:v[0] for k,v in parse_qs(self.rfile.read(size).decode("utf-8"),keep_blank_values=True).items()}
        try:code,body=self.service.submit(self.headers.get("Cookie",""),fields)
        except Exception:return self.reply(503,"storage failed")
        self.reply(code,body)

    def log_message(self,*_):pass


def main():
    secret=os.environ["CANARY_SECRET"]
    if len(secret)<32:raise ValueError("CANARY_SECRET must be at least 32 characters")
    test_recipient,real_recipient=os.getenv("TEST_MAIL_TO","test@example.invalid"),os.getenv("DEMO_REAL_MAIL_TO","real@example.invalid")
    if test_recipient==real_recipient:raise ValueError("Test and real recipients must differ")
    Handler.service=FormService(Store(),secret,test_recipient,real_recipient)
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()

if __name__=="__main__":main()
