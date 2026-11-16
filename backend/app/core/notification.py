import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from app.core.config import settings

logger = logging.getLogger("smart_edu.notifications")

# File ghi log OTP cục bộ để lập trình viên và kiểm thử viên tra cứu nhanh
_LOG_DIR = Path(__file__).resolve().parent.parent.parent / "logs"
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_NOTIFICATION_LOG_FILE = _LOG_DIR / "otp_notifications.log"


def mask_email(email: Optional[str]) -> str:
    """Ẩn bớt ký tự email để bảo mật (ví dụ: student@center.edu.vn -> s***t@center.edu.vn)"""
    if not email or "@" not in email:
        return ""
    name, domain = email.strip().split("@", 1)
    if len(name) <= 2:
        masked_name = name[0] + "***"
    else:
        masked_name = name[0] + "***" + name[-1]
    return f"{masked_name}@{domain}"


def mask_phone(phone: Optional[str]) -> str:
    """Ẩn bớt số điện thoại để bảo mật (ví dụ: 0934567890 -> 093****890)"""
    if not phone:
        return ""
    clean = phone.strip()
    if len(clean) <= 4:
        return "****"
    return clean[:3] + "****" + clean[-3:]


def _log_to_file(channel: str, recipient: str, message: str, otp_code: str):
    """Ghi nhận thông báo OTP vào file log nội bộ phục vụ debug/kiểm thử"""
    try:
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with open(_NOTIFICATION_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] [{channel}] Recipient: {recipient} | OTP: {otp_code} | {message}\n")
    except Exception as e:
        logger.warning(f"Không thể ghi log OTP vào file: {e}")


def send_otp_email(
    to_email: str,
    full_name: str,
    otp_code: str,
    expires_in_minutes: int = 15
) -> Dict[str, Any]:
    """
    Gửi mã xác thực OTP qua Email.
    - Nếu có cấu hình SMTP thực tế: kết nối và gửi email HTML chuẩn.
    - Nếu chưa cấu hình SMTP: tự động kích hoạt chế độ Giả lập (Mock Email Simulator)
      và ghi log chi tiết mà không làm gián đoạn hệ thống.
    """
    subject = f"[SMART-EDU] Mã xác thực OTP khôi phục mật khẩu: {otp_code}"
    
    html_content = f"""
    <!DOCTYPE html>
    <html lang="vi">
    <head>
      <meta charset="UTF-8">
      <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px; color: #1e293b; }}
        .card {{ max-width: 520px; margin: 0 auto; background: #ffffff; border-radius: 16px; border: 1px solid #e2e8f0; padding: 32px; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05); }}
        .brand {{ font-size: 18px; font-weight: 800; color: #4f46e5; margin-bottom: 24px; text-transform: uppercase; letter-spacing: 0.5px; }}
        .title {{ font-size: 20px; font-weight: 700; color: #0f172a; margin-bottom: 12px; }}
        .otp-box {{ background: linear-gradient(135deg, #eef2ff 0%, #f5f3ff 100%); border: 2px dashed #6366f1; border-radius: 12px; text-align: center; padding: 18px; margin: 24px 0; }}
        .otp-code {{ font-family: monospace; font-size: 32px; font-weight: 800; letter-spacing: 8px; color: #4338ca; }}
        .warning {{ font-size: 12px; color: #64748b; line-height: 1.6; margin-top: 24px; border-top: 1px solid #f1f5f9; padding-top: 16px; }}
        .badge {{ display: inline-block; background: #dcfce7; color: #166534; font-size: 11px; font-weight: 700; padding: 4px 8px; border-radius: 6px; }}
      </style>
    </head>
    <body>
      <div class="card">
        <div class="brand">🎓 SMART-EDU LMS</div>
        <div class="title">Yêu cầu Đặt lại Mật khẩu</div>
        <p>Xin chào <strong>{full_name}</strong>,</p>
        <p>Hệ thống nhận được yêu cầu cấp lại mật khẩu cho tài khoản liên kết với địa chỉ email này.</p>
        
        <div class="otp-box">
          <div style="font-size: 11px; text-transform: uppercase; color: #6366f1; font-weight: 700; margin-bottom: 6px;">Mã xác thực OTP của bạn</div>
          <div class="otp-code">{otp_code}</div>
          <div style="margin-top: 8px;"><span class="badge">Hiệu lực trong {expires_in_minutes} phút</span></div>
        </div>

        <p>Vui lòng nhập mã này vào trang khôi phục mật khẩu để hoàn tất thiết lập mật khẩu mới.</p>
        <div class="warning">
          ⚠️ <strong>Lưu ý bảo mật:</strong> Tuyệt đối không chia sẻ mã này cho bất kỳ ai, kể cả nhân viên trung tâm. Nếu bạn không thực hiện yêu cầu này, vui lòng đổi mật khẩu ngay để bảo vệ tài khoản.
        </div>
      </div>
    </body>
    </html>
    """

    # 1. Thử gửi email qua SMTP nếu đã cấu hình
    smtp_host = getattr(settings, "SMTP_HOST", None)
    smtp_user = getattr(settings, "SMTP_USER", None)
    smtp_password = getattr(settings, "SMTP_PASSWORD", None)

    if smtp_host and smtp_user and smtp_password:
        try:
            port = getattr(settings, "SMTP_PORT", 587)
            use_tls = getattr(settings, "SMTP_TLS", True)
            from_email = getattr(settings, "EMAILS_FROM_EMAIL", smtp_user)
            from_name = getattr(settings, "EMAILS_FROM_NAME", "SMART-EDU LMS")

            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{from_name} <{from_email}>"
            msg["To"] = to_email

            text_fallback = f"Xin chao {full_name}, Ma OTP cua ban la: {otp_code}. Ma co hieu luc trong {expires_in_minutes} phut."
            msg.attach(MIMEText(text_fallback, "plain", "utf-8"))
            msg.attach(MIMEText(html_content, "html", "utf-8"))

            if port == 465:
                server = smtplib.SMTP_SSL(smtp_host, port, timeout=10)
            else:
                server = smtplib.SMTP(smtp_host, port, timeout=10)
                if use_tls:
                    server.starttls()

            server.login(smtp_user, smtp_password)
            server.sendmail(from_email, [to_email], msg.as_string())
            server.quit()

            logger.info(f"✅ [EMAIL SENT] Đã gửi mã OTP thực tế tới: {to_email}")
            _log_to_file("EMAIL_SMTP", to_email, "Gửi email SMTP thực tế thành công", otp_code)
            return {"success": True, "mode": "SMTP_REAL", "recipient": to_email}
        except Exception as e:
            logger.error(f"❌ Lỗi khi gửi email SMTP ({e}). Chuyển sang chế độ giả lập an toàn.")

    # 2. Chế độ giả lập (Mock / Simulated Delivery)
    logger.info(f"📧 [EMAIL SIMULATED] Mã OTP {otp_code} đã được gửi tới {to_email} (Tên: {full_name})")
    _log_to_file("EMAIL_SIMULATED", to_email, f"Gửi email giả lập thành công (Hiệu lực: {expires_in_minutes}m)", otp_code)
    return {"success": True, "mode": "SIMULATED", "recipient": to_email}


def send_otp_sms(
    to_phone: str,
    full_name: str,
    otp_code: str,
    expires_in_minutes: int = 15
) -> Dict[str, Any]:
    """
    Gửi mã xác thực OTP qua tin nhắn SMS tới số điện thoại.
    - Hỗ trợ gửi SMS thực tế qua Twilio Gateway nếu cấu hình tài khoản.
    - Tự động fallback sang chế độ Giả lập SMS (Simulated SMS Gateway) và ghi log.
    """
    clean_phone = to_phone.strip()
    sms_body = (
        f"[SMART-EDU] Ma OTP khoi phuc mat khau cua ban la: {otp_code}. "
        f"Ma co hieu luc trong {expires_in_minutes} phut. Tuyet doi khong chia se cho ai."
    )

    # 1. Thử gửi qua Twilio nếu có cấu hình
    twilio_sid = getattr(settings, "TWILIO_ACCOUNT_SID", None)
    twilio_token = getattr(settings, "TWILIO_AUTH_TOKEN", None)
    twilio_from = getattr(settings, "TWILIO_PHONE_NUMBER", None)

    if twilio_sid and twilio_token and twilio_from:
        try:
            import urllib.request
            import urllib.parse
            import base64

            # Định dạng số điện thoại quốc tế nếu bắt đầu bằng 0
            formatted_phone = clean_phone
            if formatted_phone.startswith("0"):
                formatted_phone = "+84" + formatted_phone[1:]

            url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
            post_data = urllib.parse.urlencode({
                "To": formatted_phone,
                "From": twilio_from,
                "Body": sms_body
            }).encode("utf-8")

            auth_str = f"{twilio_sid}:{twilio_token}"
            auth_b64 = base64.b64encode(auth_str.encode("utf-8")).decode("utf-8")

            req = urllib.request.Request(
                url,
                data=post_data,
                headers={
                    "Authorization": f"Basic {auth_b64}",
                    "Content-Type": "application/x-www-form-urlencoded"
                }
            )

            with urllib.request.urlopen(req, timeout=10) as response:
                if response.status in (200, 201):
                    logger.info(f"✅ [SMS SENT] Đã gửi SMS Twilio thực tế tới: {formatted_phone}")
                    _log_to_file("SMS_TWILIO", formatted_phone, "Gửi SMS thực tế thành công", otp_code)
                    return {"success": True, "mode": "TWILIO_REAL", "recipient": formatted_phone}
        except Exception as e:
            logger.error(f"❌ Lỗi khi gửi SMS qua Twilio ({e}). Chuyển sang chế độ giả lập SMS.")

    # 2. Chế độ giả lập SMS (Mock SMS Simulator)
    logger.info(f"📱 [SMS SIMULATED] Mã OTP {otp_code} đã được gửi tới SĐT {clean_phone} (Nội dung: {sms_body})")
    _log_to_file("SMS_SIMULATED", clean_phone, f"Gửi tin nhắn SMS giả lập thành công (Hiệu lực: {expires_in_minutes}m)", otp_code)
    return {"success": True, "mode": "SIMULATED", "recipient": clean_phone}


def dispatch_otp(
    user_email: Optional[str],
    user_phone: Optional[str],
    full_name: str,
    otp_code: str,
    channel: str = "ALL",
    expires_in_minutes: int = 15
) -> Dict[str, Any]:
    """
    Điều phối gửi mã OTP đồng thời hoặc theo kênh được chỉ định:
    - channel='ALL': Gửi cả Email và SMS
    - channel='EMAIL': Chỉ gửi qua Email
    - channel='SMS': Chỉ gửi qua SMS
    """
    channels_sent: List[str] = []
    sent_email_masked: Optional[str] = None
    sent_phone_masked: Optional[str] = None

    target_channel = (channel or "ALL").upper().strip()

    # Gửi qua Email
    if target_channel in ("ALL", "EMAIL") and user_email:
        send_otp_email(to_email=user_email, full_name=full_name, otp_code=otp_code, expires_in_minutes=expires_in_minutes)
        channels_sent.append("EMAIL")
        sent_email_masked = mask_email(user_email)

    # Gửi qua SMS
    if target_channel in ("ALL", "SMS") and user_phone:
        send_otp_sms(to_phone=user_phone, full_name=full_name, otp_code=otp_code, expires_in_minutes=expires_in_minutes)
        channels_sent.append("SMS")
        sent_phone_masked = mask_phone(user_phone)

    return {
        "channels": channels_sent,
        "sent_to_email": sent_email_masked,
        "sent_to_phone": sent_phone_masked,
    }
