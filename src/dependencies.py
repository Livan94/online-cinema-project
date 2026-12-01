from src.services.email import EmailSender, send_email


def get_email_sender() -> EmailSender:
    return send_email
