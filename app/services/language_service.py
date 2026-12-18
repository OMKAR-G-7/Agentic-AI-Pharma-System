import re
import unicodedata

from app.services.order_extraction_service import NUMBER_PATTERN, parse_quantity


COMMAND_ALIASES = {

    # Greetings
    "नमस्ते": "hello",
    "नमस्कार": "hello",

    # Hindi cart commands
    "मेरा कार्ट दिखाओ": "show my cart",
    "मेरा कार्ट दिखाइए": "show my cart",
    "कार्ट दिखाओ": "show my cart",
    "मेरे कार्ट में क्या है": "show my cart",

    # Marathi cart commands
    "माझी कार्ट दाखवा": "show my cart",
    "माझा कार्ट दाखवा": "show my cart",
    "कार्ट दाखवा": "show my cart",
    "माझ्या कार्टमध्ये काय आहे": "show my cart",

    # Hindi price queries
    "कुल कीमत कितनी है": "how much is my total",
    "कुल कितने पैसे हुए": "how much is my total",
    "कितने पैसे देने हैं": "how much is my total",
    "कुल बिल कितना है": "how much is my total",

    # Marathi price queries
    "एकूण किंमत किती आहे": "how much is my total",
    "एकूण किती पैसे झाले": "how much is my total",
    "बिल किती झाले": "how much is my total",
    "एकूण बिल किती आहे": "how much is my total",

    # Clear cart
    "मेरा कार्ट खाली करो": "clear my cart",
    "कार्ट खाली करो": "clear my cart",
    "माझा कार्ट रिकामा करा": "clear my cart",
    "कार्ट रिकामा करा": "clear my cart",

    # Checkout
    "चेकआउट करो": "checkout",
    "चेकआउट करा": "checkout",
    "चेकआउट": "checkout",

    # Contextual cart edits and saved delivery addresses
    "remove the previous medicine": "remove last medicine",
    "पिछली दवा हटाओ": "remove last medicine",
    "मागील औषध काढा": "remove last medicine",
    "use my saved address": "existing address",
    "मेरा सहेजा हुआ पता इस्तेमाल करो": "existing address",
    "माझा जतन केलेला पत्ता वापरा": "existing address",

    # Hinglish commands
    "mera cart dikhao": "show my cart",
    "majha cart dakhva": "show my cart",
    "cart dikhao": "show my cart",
    "cart dakhva": "show my cart",
    "total kitna hai": "how much is my total",
    "bill kitna hai": "how much is my total",
    "bill kiti zale": "how much is my total",
    "cart khali karo": "clear my cart",
    "cart rikama kara": "clear my cart",
    "mera order kaha hai": "track my order",
    "mera order kahan hai": "track my order",
    "मेरा ऑर्डर कहाँ है": "track my order",
    "माझी ऑर्डर कुठे आहे": "track my order"
}


CONFIRMATION_ALIASES = {

    # Hindi
    "हाँ": "yes",
    "हां": "yes",
    "जी हाँ": "yes",
    "नहीं": "no",
    "नही": "no",
    "रद्द करो": "cancel",

    # Marathi
    "हो": "yes",
    "होय": "yes",
    "नाही": "no",
    "नको": "no",
    "रद्द करा": "cancel",

    # Romanized
    "haan": "yes",
    "han": "yes",
    "nahi": "no",
    "nahin": "no",
    "ho": "yes",
    "nako": "no"
}


CONFIRMATION_STAGES = {
    "CONFIRM_PRODUCT",
    "ADDED_TO_CART",
    "ASK_CHECKOUT",
    "CHECKOUT_VALIDATED",
    "CONFIRM_VOICE_ORDER",
    "CONFIRM_CLEAR_CART",
    "CONFIRM_VOICE_CART_EDIT",
    "DELIVERY_SELECT",
    "DELIVERY_NEW",
    "DELIVERY_CONFIRM",
}


DEVANAGARI_DIGITS = str.maketrans(
    "०१२३४५६७८९",
    "0123456789"
)


MIXED_REQUEST = re.compile(
    r"^(?:(?:mujhe|mala|मुझे|मला)\s+(.+?)\s+(?:chahiye|pahije|pahijet|चाहिए|पाहिजे|पाहिजेत|हवे|हव्यात)"
    r"|(?:add\s+karo|add\s+kara|add\s+करो|add\s+करा)\s+(.+))$",
    re.IGNORECASE,
)
MIXED_NUMBER = {
    "ek": 1, "एक": 1,
    "do": 2, "don": 2, "दो": 2, "दोन": 2,
    "teen": 3, "tin": 3, "तीन": 3,
    "char": 4, "chaar": 4, "चार": 4,
    "paanch": 5, "panch": 5, "pach": 5, "पांच": 5, "पाँच": 5, "पाच": 5,
    "chhe": 6, "chhah": 6, "saha": 6, "छह": 6, "सहा": 6,
    "saat": 7, "sat": 7, "सात": 7,
    "aath": 8, "आठ": 8,
    "nau": 9, "nauu": 9, "नौ": 9, "नऊ": 9,
    "das": 10, "daha": 10, "दस": 10, "दहा": 10,
}
MIXED_NEGATIVE = {"nahi", "nahin", "nako", "mat", "नहीं", "नही", "नको", "मत"}


def _normalize_mixed_order(text, stage):
    match = MIXED_REQUEST.fullmatch(text)
    if not match:
        return None
    body = next(group for group in match.groups() if group)
    if MIXED_NEGATIVE.intersection(body.casefold().split()):
        return "cancel"
    head, separator, rest = body.partition(" ")
    number = MIXED_NUMBER.get(head.casefold())
    if number is not None:
        body = f"{number}{separator}{rest}"
    if re.fullmatch(r"[1-9]\d{0,5}(?:\s+(?:units?|tablets?|capsules?))?", body, re.IGNORECASE):
        return body if stage == "SELECT_QUANTITY" else "please specify a catalogue medicine"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .,/&+-]{0,130}", body):
        return None
    return ("I need " if re.match(r"\d+\s", body) else "I need some ") + body


def normalize_multilingual_command(
    message: str,
    stage=None
) -> str:

    original = unicodedata.normalize(
        "NFC",
        message
    ).strip()

    text = original.translate(
        DEVANAGARI_DIGITS
    )

    key = re.sub(
        r"\s+",
        " ",
        text.casefold()
    ).strip().rstrip(".?!।")

    if key in COMMAND_ALIASES:

        return COMMAND_ALIASES[key]

    if stage in {"SELECT_QUANTITY", "SELECT_STRENGTH", "SELECT_PRODUCT", "DELIVERY_SELECT"}:
        number = MIXED_NUMBER.get(key)
        if number is not None:
            return str(number)

    quantity_change = re.fullmatch(rf"(?:change|set|update) (?:the )?quantity to ({NUMBER_PATTERN})", key)
    if quantity_change:
        return f"make it {parse_quantity(quantity_change[1])}"

    if stage in CONFIRMATION_STAGES:

                # Repeated negative speech recognition output
        # must remain a cancellation command.

        negative_tokens = re.findall(
            r"\w+",
            key
        )

        if (
            negative_tokens
            and all(
                token in {"no", "nope"}
                for token in negative_tokens
            )
        ):

            return "no"

        if key in CONFIRMATION_ALIASES:

            return CONFIRMATION_ALIASES[key]

        if key in {
            "yes",
            "y",
            "no",
            "n",
            "nope",
            "confirm",
            "yes confirm",
            "yes please",
            "no thanks",
            "no thank you",
            "nothing else",
            "cancel",
            "stop",
            "proceed",
            "later",
            "not now",
            "sure"
        }:

            return key

    return _normalize_mixed_order(" ".join(text.split()).rstrip(".?!।"), stage) or text
