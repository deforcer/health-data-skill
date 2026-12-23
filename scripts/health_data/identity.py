"""Recognize owner labels before keeping either structured data or free text."""

import re
import unicodedata


class OwnershipError(ValueError):
    """A source must be quarantined before any of its rows can be used."""


KNOWN = {
    "patient",
    "patientid",
    "patientidentifier",
    "patientname",
    "patientfullname",
    "nameofpatient",
    "person",
    "personid",
    "personidentifier",
    "personname",
    "owner",
    "ownerid",
    "ownername",
    "subject",
    "subjectid",
    "participantid",
    "participant",
    "memberid",
    "profileid",
    "userid",
    "user",
    "accountid",
    "fullname",
    "familymember",
    "medicalrecordnumber",
    "mrn",
    "пациент",
    "пациентка",
    "фио",
    "фиопациента",
    "идпациента",
    "idпациента",
    "идентификаторпациента",
    "имяпациента",
    "номеркарты",
    "владелец",
    "пользователь",
    "кодпациента",
    "paciente",
    "idpaciente",
    "nombredelpaciente",
    "nomdupatient",
    "patientenid",
    "patientenname",
}
PERSON_WORD = re.compile(
    r"\b(?:patient(?:s|en)?|person|participant|subject|owner|member|profile|user|paciente|пациент\w*|фио|владел\w*|пользовател\w*)\b"
)


def owner_label(label):
    """Return known, uncertain, or None. Do not normalize actual subject values."""
    if len(label) > 128:
        return None
    label = unicodedata.normalize("NFKC", label)
    parts = re.sub(r"([a-zа-я])([A-ZА-Я])", r"\1 \2", label).casefold()
    parts = re.sub(r"[\W_]+", " ", parts).strip()
    compact = parts.replace(" ", "")
    if compact in KNOWN:
        return "known"
    if PERSON_WORD.search(parts) or compact.startswith(("patient", "фио", "пациент")):
        return "uncertain"
    return None


def belongs_to_project(ctx, attributes, classify=owner_label):
    for key, value in attributes.items():
        label = classify(key) if len(key) <= 128 else owner_label(key)
        if label and (label != "known" or not ctx.belongs(str(value).strip())):
            return False
    return True
