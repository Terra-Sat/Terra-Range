"""WhatsApp language options kept separate from each recipient's SMS language."""

WHATSAPP_LANGUAGES = (
    ("en", "English"),
    ("sw", "Kiswahili"),
    ("ar", "العربية"),
    ("am", "አማርኛ"),
    ("so", "Soomaali"),
    ("om", "Afaan Oromoo"),
)

WHATSAPP_LANGUAGE_CHOICES = tuple((code, label) for code, label in WHATSAPP_LANGUAGES)
WHATSAPP_LANGUAGE_CODES = tuple(code for code, _ in WHATSAPP_LANGUAGES)
