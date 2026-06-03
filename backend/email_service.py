import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

SMTP_EMAIL = os.getenv("SMTP_EMAIL")
SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD")
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587

def send_login_notification(to_email: str, username: str, user_ip: str = "Unknown"):
    """
    Sends an email notification to the user upon successful login.
    Uses Gmail SMTP. Must have SMTP_EMAIL and SMTP_APP_PASSWORD set in .env.
    """
    if not SMTP_EMAIL or not SMTP_APP_PASSWORD:
        print("\033[93m[Email Service] Missing SMTP_EMAIL or SMTP_APP_PASSWORD. Skipping email.\033[0m")
        return

    # Don't send an email if the user didn't provide one during registration
    if not to_email:
        return

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "New Login Detected - Appointment Reminder"
        msg["From"] = SMTP_EMAIL
        msg["To"] = to_email

        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S UTC")

        text_content = f"""
        Hello {username},

        A new login was detected on your Appointment Reminder account.

        Time: {current_time}
        IP Address: {user_ip}

        If this was you, you can safely ignore this email.
        If you did not log in, please secure your account immediately by changing your password.

        Regards,
        Appointment Reminder Security Team
        """

        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #eee; border-radius: 8px;">
                    <h2 style="color: #25D366; text-align: center;">New Login Detected</h2>
                    <p>Hello <strong>{username}</strong>,</p>
                    <p>A new login was detected on your Appointment Reminder account.</p>
                    <div style="background: #f9f9f9; padding: 15px; border-radius: 5px; margin: 20px 0;">
                        <p style="margin: 0;"><strong>Time:</strong> {current_time}</p>
                        <p style="margin: 0;"><strong>IP Address:</strong> {user_ip}</p>
                    </div>
                    <p>If this was you, you can safely ignore this email.</p>
                    <p style="color: #d9534f;">If you did not log in, please secure your account immediately by changing your password.</p>
                    <hr style="border: none; border-top: 1px solid #eee; margin: 30px 0;" />
                    <p style="font-size: 12px; color: #888; text-align: center;">
                        Appointment Reminder Security Team
                    </p>
                </div>
            </body>
        </html>
        """

        msg.attach(MIMEText(text_content, "plain"))
        msg.attach(MIMEText(html_content, "html"))

        # Connect and send
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.sendmail(SMTP_EMAIL, to_email, msg.as_string())
        server.quit()
        print(f"\033[92m[Email Service] Login notification sent to {to_email}\033[0m")
        
    except Exception as e:
        print(f"\033[91m[Email Service] Failed to send email to {to_email}: {e}\033[0m")

def send_appointment_confirmation(to_email: str, customer_name: str, title: str, dt_str: str, phone: str = ""):
    """Sends an appointment confirmation email."""
    if not SMTP_EMAIL or not SMTP_APP_PASSWORD or not to_email:
        return
        
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Appointment Confirmed"
        msg["From"] = SMTP_EMAIL
        msg["To"] = to_email

        phone_html = f"<p><strong>Contact Phone:</strong> {phone}</p>" if phone else ""

        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #eee; border-radius: 8px;">
                    <h2 style="color: #25D366; text-align: center;">Appointment Confirmed!</h2>
                    <p>Hello <strong>{customer_name}</strong>,</p>
                    <p>Your appointment <strong>'{title}'</strong> is confirmed.</p>
                    <div style="background: #f9f9f9; padding: 15px; border-radius: 5px; margin: 20px 0;">
                        <p style="margin: 0; text-align: center; font-size: 18px;"><strong>{dt_str}</strong></p>
                    </div>
                    <p><strong>Customer Name:</strong> {customer_name}</p>
                    <p><strong>Contact Email:</strong> {to_email}</p>
                    {phone_html}
                    <br/>
                    <p>See you soon!</p>
                </div>
            </body>
        </html>
        """
        msg.attach(MIMEText(html_content, "html"))
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.sendmail(SMTP_EMAIL, to_email, msg.as_string())
        server.quit()
        print(f"\033[92m[Email Service] Confirmation sent to {to_email}\033[0m")
    except Exception as e:
        print(f"\033[91m[Email Service] Error sending to {to_email}: {e}\033[0m")

def send_appointment_reminder(to_email: str, customer_name: str, title: str, dt_str: str, phone: str = ""):
    """Sends an appointment reminder email."""
    if not SMTP_EMAIL or not SMTP_APP_PASSWORD or not to_email:
        return
        
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Reminder: Upcoming Appointment"
        msg["From"] = SMTP_EMAIL
        msg["To"] = to_email

        phone_html = f"<p><strong>Contact Phone:</strong> {phone}</p>" if phone else ""

        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #eee; border-radius: 8px;">
                    <h2 style="color: #f39c12; text-align: center;">Appointment Reminder</h2>
                    <p>Hello <strong>{customer_name}</strong>,</p>
                    <p>This is a reminder for your upcoming appointment <strong>'{title}'</strong>.</p>
                    <div style="background: #f9f9f9; padding: 15px; border-radius: 5px; margin: 20px 0;">
                        <p style="margin: 0; text-align: center; font-size: 18px;"><strong>{dt_str}</strong></p>
                    </div>
                    <p><strong>Customer Name:</strong> {customer_name}</p>
                    <p><strong>Contact Email:</strong> {to_email}</p>
                    {phone_html}
                    <br/>
                    <p>Please make sure to be on time.</p>
                </div>
            </body>
        </html>
        """
        msg.attach(MIMEText(html_content, "html"))
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.sendmail(SMTP_EMAIL, to_email, msg.as_string())
        server.quit()
        print(f"\033[92m[Email Service] Reminder sent to {to_email}\033[0m")
    except Exception as e:
        print(f"\033[91m[Email Service] Error sending to {to_email}: {e}\033[0m")
