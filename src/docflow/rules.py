"""The rulebook: every check and routing reason in plain language, with what to do next.

Validation messages are precise but technical ("line 1: 10.99 x 9.00 = 98.91 but amount
is 131.88"). A clerk needs three things instead: what is wrong, how serious it is, and the
next step. Each rule below has a short title and an action in English and German; the
technical message stays available as the detail.

Severity:
  stop  : a fraud or payment-safety signal. Do not pay until it is resolved.
  check : a value is missing, unreadable or does not add up. Compare with the page.
"""
from __future__ import annotations

import re

STOP, CHECK = "stop", "check"

# code -> (severity, title en, title de, action en, action de)
RULES: dict[str, tuple[str, str, str, str, str]] = {
    # ------------------------------------------------------------ fraud / payment safety
    "iban_blocked": (STOP, "Bank account is on the block list", "Bankkonto ist gesperrt",
                     "Do not pay. Check with the vendor by phone, using a number from your records.",
                     "Nicht zahlen. Beim Lieferanten telefonisch nachfragen, mit einer Nummer aus Ihren Unterlagen."),
    "vendor_blocked": (STOP, "Vendor is blocked", "Lieferant ist gesperrt",
                       "Do not pay. Ask whoever blocked the vendor before unblocking it in Master data.",
                       "Nicht zahlen. Vor dem Entsperren in den Stammdaten mit der zuständigen Person klären."),
    "iban_master": (STOP, "Bank account differs from the vendor's known account", "Bankkonto weicht vom hinterlegten Konto ab",
                    "A classic fraud pattern. Confirm the change by phone, using a number from your records, not one on the invoice.",
                    "Typisches Betrugsmuster. Änderung telefonisch bestätigen lassen, mit einer Nummer aus Ihren Unterlagen, nicht von der Rechnung."),
    "qr:iban": (STOP, "Bank account differs from the payment QR code", "Bankkonto weicht vom Zahlungs-QR-Code ab",
                "The printed IBAN and the QR code disagree. One of them may have been altered. Compare both with the vendor's known account.",
                "Gedruckte IBAN und QR-Code stimmen nicht überein. Eines davon könnte verändert sein. Beide mit dem bekannten Konto vergleichen."),
    "injection": (STOP, "Text on the document tries to instruct the system", "Text im Dokument versucht, das System anzuweisen",
                  "Someone may be trying to manipulate automatic processing. Check every field by hand, especially the bank account and amount.",
                  "Möglicher Manipulationsversuch. Alle Felder von Hand prüfen, besonders Bankkonto und Betrag."),
    "hidden_text": (STOP, "The PDF contains hidden text", "Das PDF enthält versteckten Text",
                    "Invisible text is a known way to mislead automatic readers. Check the fields against what is visibly printed.",
                    "Unsichtbarer Text ist ein bekannter Trick, um automatische Leser zu täuschen. Felder mit dem sichtbaren Druckbild vergleichen."),
    "bank_change": (STOP, "Invoice announces new bank details", "Rechnung kündigt neue Bankverbindung an",
                    "Changed bank details are the most common invoice fraud. Confirm by phone before paying to a new account.",
                    "Geänderte Bankdaten sind der häufigste Rechnungsbetrug. Vor der Zahlung an ein neues Konto telefonisch bestätigen."),
    "einvoice_mismatch": (STOP, "E-invoice data differs from the printed invoice", "E-Rechnungsdaten weichen von der gedruckten Rechnung ab",
                          "The embedded XML and the visible PDF disagree. The XML is legally binding: check which values are right with the vendor.",
                          "Eingebettetes XML und sichtbares PDF stimmen nicht überein. Das XML ist maßgeblich: Werte mit dem Lieferanten klären."),
    "duplicate": (STOP, "Possible duplicate invoice", "Mögliche Doppelrechnung",
                  "This vendor already sent an invoice with this number. Check that it has not been paid already.",
                  "Dieser Lieferant hat bereits eine Rechnung mit dieser Nummer geschickt. Prüfen, ob sie schon bezahlt wurde."),
    # ------------------------------------------------------------ payment details
    "iban": (CHECK, "IBAN is not valid", "IBAN ist ungültig",
             "Usually a misread digit. Correct it from the page; if the printed IBAN itself is invalid, ask the vendor.",
             "Meist eine falsch gelesene Ziffer. Von der Seite korrigieren; ist die gedruckte IBAN selbst ungültig, beim Lieferanten nachfragen."),
    "iban_not_extracted": (CHECK, "IBAN on the page was not read", "IBAN auf der Seite wurde nicht erkannt",
                           "Type the IBAN from the page into the field.", "IBAN von der Seite in das Feld übernehmen."),
    "qr_iban": (CHECK, "QR-IBAN needs a QR reference", "QR-IBAN braucht eine QR-Referenz",
                "Swiss QR-IBANs only accept 27-digit QR references. Check the reference and the IBAN.",
                "Schweizer QR-IBANs akzeptieren nur 27-stellige QR-Referenzen. Referenz und IBAN prüfen."),
    "payment_reference": (CHECK, "Payment reference is not valid", "Zahlungsreferenz ist ungültig",
                          "Its check digit fails. Correct it from the page.", "Die Prüfziffer stimmt nicht. Von der Seite korrigieren."),
    "qr:total": (CHECK, "Amount differs from the payment QR code", "Betrag weicht vom Zahlungs-QR-Code ab",
                 "Compare the total with the page. The QR amount is what the bank will be asked to pay.",
                 "Gesamtbetrag mit der Seite vergleichen. Der QR-Betrag ist das, was die Bank überweist."),
    "qr:currency": (CHECK, "Currency differs from the payment QR code", "Währung weicht vom Zahlungs-QR-Code ab",
                    "Check the currency on the page.", "Währung auf der Seite prüfen."),
    "qr:reference": (CHECK, "Reference differs from the payment QR code", "Referenz weicht vom Zahlungs-QR-Code ab",
                     "Use the reference from the QR code.", "Referenz aus dem QR-Code übernehmen."),
    # ------------------------------------------------------------ amounts
    "line_math": (CHECK, "A line total does not add up", "Eine Positionssumme stimmt nicht",
                  "Quantity × unit price differs from the line amount. Compare the highlighted line with the page.",
                  "Menge × Einzelpreis ergibt nicht den Positionsbetrag. Markierte Zeile mit der Seite vergleichen."),
    "lines_sum": (CHECK, "Line items do not add up to the total", "Positionen ergeben nicht die Summe",
                  "A line may be missing or misread. Compare the line items with the page.",
                  "Eine Position fehlt oder wurde falsch gelesen. Positionen mit der Seite vergleichen."),
    "totals": (CHECK, "Net + VAT ≠ total", "Netto + MwSt. ≠ Gesamtbetrag",
               "One of the three amounts is misread. Compare them with the page.",
               "Einer der drei Beträge wurde falsch gelesen. Mit der Seite vergleichen."),
    "total_is_gross": (CHECK, "The total may be the net amount", "Gesamtbetrag ist evtl. der Nettobetrag",
                       "Check that the total includes VAT.", "Prüfen, ob der Gesamtbetrag die MwSt. enthält."),
    "vat_math": (CHECK, "VAT amount does not match the rates", "MwSt.-Betrag passt nicht zu den Sätzen",
                 "Compare the VAT amount and rates with the page.", "MwSt.-Betrag und -Sätze mit der Seite vergleichen."),
    "vat_rate": (CHECK, "Unusual VAT rate", "Ungewöhnlicher MwSt.-Satz",
                 "Check the VAT amount and net amount. A wrong rate can also mean a wrong invoice.",
                 "MwSt.- und Nettobetrag prüfen. Ein falscher Satz kann auch auf eine fehlerhafte Rechnung hindeuten."),
    "total_positive": (CHECK, "Total is zero or negative", "Gesamtbetrag ist null oder negativ",
                       "Is this a credit note? Then file it as one; otherwise correct the total.",
                       "Handelt es sich um eine Gutschrift? Dann als solche ablegen, sonst Betrag korrigieren."),
    "total_uncorroborated": (CHECK, "Total could not be confirmed", "Gesamtbetrag nicht bestätigt",
                             "Nothing else on the page (line items, net + VAT, QR code) confirms the total. Check it against the page.",
                             "Nichts sonst auf der Seite (Positionen, Netto + MwSt., QR-Code) bestätigt den Betrag. Mit der Seite vergleichen."),
    # ------------------------------------------------------------ master data / ERP
    "vendor_master": (CHECK, "Vendor not found in master data", "Lieferant nicht in den Stammdaten",
                      "A new vendor or a misread name. Correct the name, or add the vendor in Master data after checking it.",
                      "Neuer Lieferant oder falsch gelesener Name. Namen korrigieren oder Lieferant nach Prüfung in den Stammdaten anlegen."),
    "po_exists": (CHECK, "Purchase order not found or closed", "Bestellung nicht gefunden oder geschlossen",
                  "Check the PO number on the page, or ask purchasing.", "Bestellnummer auf der Seite prüfen oder beim Einkauf nachfragen."),
    "po_vendor": (CHECK, "Purchase order belongs to another vendor", "Bestellung gehört zu einem anderen Lieferanten",
                  "Check the PO number and the vendor.", "Bestellnummer und Lieferant prüfen."),
    "po_amount": (CHECK, "Amount exceeds the purchase order", "Betrag übersteigt die Bestellung",
                  "Ask purchasing to approve the difference.", "Mehrbetrag vom Einkauf freigeben lassen."),
    "vat_id_format": (CHECK, "VAT ID looks wrong", "USt-IdNr. sieht fehlerhaft aus",
                      "Check it on the page.", "Auf der Seite prüfen."),
    "currency": (CHECK, "Unknown currency", "Unbekannte Währung", "Use a three-letter code such as EUR or CHF.",
                 "Dreistelligen Code wie EUR oder CHF verwenden."),
    # ------------------------------------------------------------ fields and dates
    "required": (CHECK, "A required field is missing", "Ein Pflichtfeld fehlt",
                 "Fill it in from the page.", "Von der Seite übernehmen."),
    "date": (CHECK, "A date is not plausible", "Ein Datum ist nicht plausibel",
             "Check the date on the page (day and month may be swapped).", "Datum auf der Seite prüfen (Tag und Monat vertauscht?)."),
    "due_after_issue": (CHECK, "Due date is before the invoice date", "Fälligkeit liegt vor dem Rechnungsdatum",
                        "Check both dates on the page.", "Beide Daten auf der Seite prüfen."),
    "payment_term": (CHECK, "Payment term is implausibly long", "Zahlungsziel ist unplausibel lang",
                     "More than a year between invoice date and due date: one of the dates is probably misread. Check both on the page.",
                     "Mehr als ein Jahr zwischen Rechnungs- und Fälligkeitsdatum: eines der Daten ist vermutlich falsch gelesen. Beide auf der Seite prüfen."),
    "low_confidence": (CHECK, "A value could not be read reliably", "Ein Wert wurde nicht sicher erkannt",
                       "Compare the highlighted field with the page.", "Markiertes Feld mit der Seite vergleichen."),
    # ------------------------------------------------------------ document level
    "not_grounded": (CHECK, "Values could not be checked against the page", "Werte konnten nicht mit der Seite abgeglichen werden",
                     "There is no text layer or OCR for this page. Compare the key fields with the page yourself.",
                     "Für diese Seite gibt es keine Textebene und keine Texterkennung. Wichtige Felder selbst mit der Seite vergleichen."),
    "unknown_type": (CHECK, "Document type unknown", "Dokumenttyp unbekannt",
                     "Choose the right type at the top of the panel.", "Oben im Bereich den richtigen Typ wählen."),
    "unsure_type": (CHECK, "Document type is uncertain", "Dokumenttyp ist unsicher",
                    "Confirm or change the type at the top of the panel.", "Typ oben im Bereich bestätigen oder ändern."),
    "other": (CHECK, "Needs a look", "Bitte prüfen", "See the detail below.", "Siehe Details unten."),
}

FIELD_DE = {
    "vendor_name": "Lieferant", "vendor_address": "Lieferantenadresse", "vendor_vat_id": "USt-IdNr.", "vendor_iban": "IBAN",
    "payment_reference": "Zahlungsreferenz", "customer_name": "Kunde", "invoice_number": "Rechnungsnummer",
    "invoice_date": "Rechnungsdatum", "due_date": "Fälligkeitsdatum", "po_number": "Bestellnummer", "currency": "Währung",
    "subtotal": "Nettobetrag", "tax_amount": "MwSt.-Betrag", "total": "Gesamtbetrag", "date": "Datum",
    "order_date": "Bestelldatum", "delivery_date": "Lieferdatum", "buyer_name": "Besteller",
}


def field_label(field: str, lang: str = "en") -> str:
    leaf = re.sub(r"\[\d+\]", "", field).split(".")[-1]
    if lang == "de":
        return FIELD_DE.get(leaf, leaf.replace("_", " "))
    en = {"vendor_iban": "IBAN", "vendor_vat_id": "VAT ID", "po_number": "PO number", "tax_amount": "VAT amount"}
    s = en.get(leaf) or leaf.replace("_", " ")
    return s[:1].upper() + s[1:]


def rule_code(check_id: str) -> str:
    """'line_math:3' -> 'line_math', 'required:total' -> 'required', 'qr:iban' stays."""
    if check_id in RULES:
        return check_id
    head = check_id.split(":")[0]
    return head if head in RULES else "other"


def _item(code: str, detail: str, fields: list[str] | None = None) -> dict:
    sev, ten, tde, aen, ade = RULES.get(code, RULES["other"])
    fields = fields or []
    lab_en = ", ".join(dict.fromkeys(field_label(f) for f in fields if "[" not in f))
    lab_de = ", ".join(dict.fromkeys(field_label(f, "de") for f in fields if "[" not in f))
    if code in ("required", "low_confidence", "date") and lab_en:  # say which field
        ten, tde = f"{ten}: {lab_en}", f"{tde}: {lab_de}"
    return {"code": code, "severity": sev, "title": {"en": ten, "de": tde}, "action": {"en": aen, "de": ade},
            "detail": detail, "fields": fields}


def explain(checks: list[dict], reasons: list[str] | str | None) -> list[dict]:
    """Turn failed checks and routing reasons into the 'needs your attention' list:
    stop items first, one entry per rule (repeats are folded into the detail)."""
    items: dict[str, dict] = {}

    def add(code, detail, fields):
        key = code + ("|" + ",".join(fields) if code in ("required", "low_confidence", "date") else "")
        if key in items:
            items[key]["detail"] += "; " + detail
            items[key]["fields"] = list(dict.fromkeys(items[key]["fields"] + fields))
        else:
            items[key] = _item(code, detail, fields)

    for c in checks or []:
        if not c.get("passed") and c.get("severity") == "error":
            add(rule_code(c["id"]), c["message"], c.get("fields", []))
    if isinstance(reasons, str):
        reasons = [r.strip() for r in reasons.split(";")]
    for r in reasons or []:
        if not r or r.startswith("check failed:") or r == "all checks passed, confident":
            continue  # failed checks are already listed above, with their fields
        if m := re.match(r"low confidence on (\S+)", r):
            add("low_confidence", r, [m.group(1)])
        elif r.startswith("total not corroborated"):
            add("total_uncorroborated", r, ["total"])
        elif r.startswith("no text layer"):
            add("not_grounded", r, [])
        elif r.startswith("unknown document type"):
            add("unknown_type", r, [])
        elif r.startswith("classification confidence"):
            add("unsure_type", r, [])
        elif not re.match(r"^(subtotal|total)=", r):  # tail of a split check message
            add("other", r, [])
    order = {STOP: 0, CHECK: 1}
    return sorted(items.values(), key=lambda i: order[i["severity"]])


def catalogue() -> list[dict]:
    return [{"code": k, "severity": v[0], "title": {"en": v[1], "de": v[2]}, "action": {"en": v[3], "de": v[4]}}
            for k, v in RULES.items()]
