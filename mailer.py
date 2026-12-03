"""用 Gmail SMTP 寄信（app 的「寄送測試信」與排程的 notify.py 共用）。
需要 Gmail「應用程式密碼」（不是登入密碼），見 NOTIFY_SETUP.md。"""
import smtplib
from email.message import EmailMessage


def send_mail(gmail_user, app_password, to, subject, body):
    msg = EmailMessage()
    msg["From"] = gmail_user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(gmail_user, app_password)
        s.send_message(msg)
