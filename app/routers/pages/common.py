from pydantic import ValidationError

LABELS = {
    "email": "Email",
    "password": "Password",
    "full_name": "Full name",
    "program": "Program",
    "year_of_study": "Year of study",
    "message": "Message",
    "contact_email": "Email",
    "kind": "Kind",
    "reason": "Reason",
    "details": "Details",
}


def error_messages(exc: ValidationError) -> list[str]:
    messages = []
    for error in exc.errors():
        label = LABELS.get(error["loc"][-1], "")
        text = error["msg"].removeprefix("Value error, ")
        messages.append(f"{label}: {text}")
    return messages
