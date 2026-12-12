"""Structured e-invoices: XRechnung, ZUGFeRD / Factur-X, Peppol UBL.

Since 1 January 2025 every German business must be able to receive e-invoices (EN 16931),
and they become mandatory to send from 2027/2028. An e-invoice carries its data as XML, so
there is nothing to guess: Docflow reads the XML instead of running a model over an image.

Two shapes arrive:
  - a bare XML file: XRechnung (UBL or CII syntax), Peppol BIS (UBL);
  - a PDF with the XML embedded as an attachment: ZUGFeRD 2.x / Factur-X (CII).

For a bare XML file a readable page is rendered, so the reviewer sees the invoice as usual.
For ZUGFeRD / Factur-X the visible PDF is checked against the XML: they must agree, because
a PDF whose picture says one IBAN while its XML says another is a known fraud pattern.

``to_xrechnung`` goes the other way: an approved document as XRechnung 3.0 UBL, for ERPs
that import e-invoices.

XML from outside is untrusted: documents with a DOCTYPE or entity declarations are refused
(no entity expansion, no external entities).
"""
from __future__ import annotations

import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

UBL_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
UBL_CN_NS = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
CII_NS = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
ATTACHMENT_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "zugferd.xml", "zugferd_invoice.xml")


class EInvoiceError(ValueError):
    pass


# ---------------------------------------------------------------- tiny namespace-agnostic XPath
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el, path: str):
    """'A/B/C' by local names (namespaces ignored); first match or None."""
    cur = [el]
    for part in path.split("/"):
        nxt = []
        for c in cur:
            nxt += [ch for ch in c if _local(ch.tag) == part]
        if not nxt:
            return None
        cur = nxt
    return cur[0]


def _findall(el, path: str) -> list:
    """All elements named by the last step, under the first match of the steps before it."""
    *head, last = path.split("/")
    parent = _find(el, "/".join(head)) if head else el
    return [] if parent is None else [ch for ch in parent if _local(ch.tag) == last]


def _text(el, path: str) -> str | None:
    n = _find(el, path) if el is not None else None
    t = (n.text or "").strip() if n is not None else ""
    return t or None


def _num(el, path: str) -> float | None:
    t = _text(el, path)
    try:
        return round(float(t), 2) if t is not None else None
    except ValueError:
        return None


def _cii_date(el, path: str) -> str | None:
    t = _text(el, path)
    if t and re.fullmatch(r"\d{8}", t):
        return f"{t[:4]}-{t[4:6]}-{t[6:]}"
    return t


def parse_xml(data: bytes) -> ET.Element:
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise EInvoiceError("XML with DOCTYPE or entity declarations is refused")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise EInvoiceError(f"not well-formed XML: {e}") from e


def detect(root: ET.Element) -> str | None:
    """Human-readable format name, or None if this is not an invoice we know."""
    tag = root.tag
    if tag in (f"{{{UBL_NS}}}Invoice", f"{{{UBL_CN_NS}}}CreditNote"):
        cust = (_text(root, "CustomizationID") or "").lower()
        if "xrechnung" in cust:
            return "XRechnung (UBL)"
        if "peppol" in cust or "poacc" in cust:
            return "Peppol BIS (UBL)"
        return "UBL 2.1"
    if tag == f"{{{CII_NS}}}CrossIndustryInvoice":
        guide = (_text(root, "ExchangedDocumentContext/GuidelineSpecifiedDocumentContextParameter/ID") or "").lower()
        if "xrechnung" in guide:
            return "XRechnung (CII)"
        if "factur-x" in guide or "zugferd" in guide or "en16931" in guide or "basic" in guide or "extended" in guide:
            return "ZUGFeRD / Factur-X"
        return "UN/CEFACT CII"
    return None


# ---------------------------------------------------------------- UBL
def _ubl_party(p) -> dict:
    if p is None:
        return {}
    name = _text(p, "PartyLegalEntity/RegistrationName") or _text(p, "PartyName/Name")
    a = _find(p, "PostalAddress")
    addr = None
    if a is not None:
        parts = [_text(a, "StreetName"), " ".join(x for x in (_text(a, "PostalZone"), _text(a, "CityName")) if x),
                 _text(a, "Country/IdentificationCode")]
        addr = ", ".join(x for x in parts if x) or None
    vat = None
    for ts in _findall(p, "PartyTaxScheme"):
        cid = _text(ts, "CompanyID")
        if cid and (_text(ts, "TaxScheme/ID") or "VAT").upper() == "VAT":
            vat = cid
            break
    return {"name": name, "address": addr, "vat": vat}


def _parse_ubl(root) -> dict:
    sup = _ubl_party(_find(root, "AccountingSupplierParty/Party"))
    cus = _ubl_party(_find(root, "AccountingCustomerParty/Party"))
    pm = _find(root, "PaymentMeans")
    tot = _find(root, "LegalMonetaryTotal")
    lines = []
    for ln in [c for c in root if _local(c.tag) in ("InvoiceLine", "CreditNoteLine")]:
        qty = _num(ln, "InvoicedQuantity") if _find(ln, "InvoicedQuantity") is not None else _num(ln, "CreditedQuantity")
        lines.append({
            "description": _text(ln, "Item/Name") or _text(ln, "Item/Description"),
            "quantity": qty,
            "unit_price": _num(ln, "Price/PriceAmount"),
            "vat_rate": _num(ln, "Item/ClassifiedTaxCategory/Percent"),
            "amount": _num(ln, "LineExtensionAmount"),
        })
    return {
        "vendor_name": sup.get("name"), "vendor_address": sup.get("address"), "vendor_vat_id": sup.get("vat"),
        "vendor_iban": re.sub(r"\s", "", _text(pm, "PayeeFinancialAccount/ID") or "") or None if pm is not None else None,
        "payment_reference": _text(pm, "PaymentID") if pm is not None else None,
        "customer_name": cus.get("name"),
        "invoice_number": _text(root, "ID"),
        "invoice_date": _text(root, "IssueDate"),
        "due_date": _text(root, "DueDate") or _text(root, "PaymentMeans/PaymentDueDate"),
        "po_number": _text(root, "OrderReference/ID"),
        "currency": _text(root, "DocumentCurrencyCode"),
        "line_items": lines,
        "subtotal": _num(tot, "TaxExclusiveAmount") if tot is not None else None,
        "tax_amount": _num(root, "TaxTotal/TaxAmount"),
        "total": (_num(tot, "TaxInclusiveAmount") or _num(tot, "PayableAmount")) if tot is not None else None,
    }


# ---------------------------------------------------------------- CII (ZUGFeRD, Factur-X, XRechnung CII)
def _cii_party(p) -> dict:
    if p is None:
        return {}
    a = _find(p, "PostalTradeAddress")
    addr = None
    if a is not None:
        parts = [_text(a, "LineOne"), " ".join(x for x in (_text(a, "PostcodeCode"), _text(a, "CityName")) if x),
                 _text(a, "CountryID")]
        addr = ", ".join(x for x in parts if x) or None
    vat = None
    for reg in _findall(p, "SpecifiedTaxRegistration"):
        idn = _find(reg, "ID")
        if idn is not None and (idn.get("schemeID") or "VA").upper() == "VA" and (idn.text or "").strip():
            vat = idn.text.strip()
            break
    return {"name": _text(p, "Name"), "address": addr, "vat": vat}


def _parse_cii(root) -> dict:
    tx = _find(root, "SupplyChainTradeTransaction")
    agr = _find(tx, "ApplicableHeaderTradeAgreement") if tx is not None else None
    stl = _find(tx, "ApplicableHeaderTradeSettlement") if tx is not None else None
    sums = _find(stl, "SpecifiedTradeSettlementHeaderMonetarySummation") if stl is not None else None
    sup = _cii_party(_find(agr, "SellerTradeParty") if agr is not None else None)
    cus = _cii_party(_find(agr, "BuyerTradeParty") if agr is not None else None)
    iban = None
    if stl is not None:
        for pm in _findall(stl, "SpecifiedTradeSettlementPaymentMeans"):
            iban = _text(pm, "PayeePartyCreditorFinancialAccount/IBANID")
            if iban:
                break
    lines = []
    for ln in (_findall(tx, "IncludedSupplyChainTradeLineItem") if tx is not None else []):
        lines.append({
            "description": _text(ln, "SpecifiedTradeProduct/Name"),
            "quantity": _num(ln, "SpecifiedLineTradeDelivery/BilledQuantity"),
            "unit_price": _num(ln, "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/ChargeAmount"),
            "vat_rate": _num(ln, "SpecifiedLineTradeSettlement/ApplicableTradeTax/RateApplicablePercent"),
            "amount": _num(ln, "SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount"),
        })
    return {
        "vendor_name": sup.get("name"), "vendor_address": sup.get("address"), "vendor_vat_id": sup.get("vat"),
        "vendor_iban": re.sub(r"\s", "", iban) if iban else None,
        "payment_reference": _text(stl, "PaymentReference") if stl is not None else None,
        "customer_name": cus.get("name"),
        "invoice_number": _text(root, "ExchangedDocument/ID"),
        "invoice_date": _cii_date(root, "ExchangedDocument/IssueDateTime/DateTimeString"),
        "due_date": _cii_date(stl, "SpecifiedTradePaymentTerms/DueDateDateTime/DateTimeString") if stl is not None else None,
        "po_number": _text(agr, "BuyerOrderReferencedDocument/IssuerAssignedID") if agr is not None else None,
        "currency": _text(stl, "InvoiceCurrencyCode") if stl is not None else None,
        "line_items": lines,
        "subtotal": _num(sums, "TaxBasisTotalAmount") if sums is not None else None,
        "tax_amount": _num(sums, "TaxTotalAmount") if sums is not None else None,
        "total": (_num(sums, "GrandTotalAmount") or _num(sums, "DuePayableAmount")) if sums is not None else None,
    }


def read(data: bytes) -> tuple[str, dict]:
    """(format, invoice fields in Docflow's schema) from e-invoice XML."""
    root = parse_xml(data)
    fmt = detect(root)
    if fmt is None:
        raise EInvoiceError(f"not an e-invoice (root element {_local(root.tag)})")
    fields = _parse_cii(root) if "CII" in fmt or "ZUGFeRD" in fmt else _parse_ubl(root)
    return fmt, fields


def is_einvoice_xml(data: bytes) -> bool:
    head = data[:2048].lstrip()
    return head.startswith(b"<") and (b"CrossIndustryInvoice" in head or b"ubl:schema:xsd:Invoice-2" in head
                                      or b"ubl:schema:xsd:CreditNote-2" in head)


def from_pdf(data: bytes) -> tuple[str, bytes] | None:
    """The embedded ZUGFeRD / Factur-X / XRechnung XML of a PDF, as (attachment name, bytes)."""
    import pypdfium2 as pdfium

    from .intake import PDFIUM_LOCK

    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except Exception:  # noqa: BLE001
            return None
        try:
            found = []
            for i in range(pdf.count_attachments()):
                att = pdf.get_attachment(i)
                name = (att.get_name() or "").strip()
                if name.lower().endswith(".xml"):
                    found.append((name, bytes(att.get_data())))
        finally:
            pdf.close()
    found.sort(key=lambda x: x[0].lower() not in ATTACHMENT_NAMES)  # standard names first
    for name, xml in found:
        if is_einvoice_xml(xml):
            return name, xml
    return None


# ---------------------------------------------------------------- a readable page for XML-only invoices
def render_pdf(fmt: str, f: dict) -> bytes:
    """A plain, readable rendering of the XML so the review screen has a page to show. Every
    value printed here comes from the XML, so grounding finds it."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    y = H - 50

    def line(txt, x=45, size=10, bold=False, right=None):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        if right is not None:
            c.drawRightString(right, y, txt)
        else:
            c.drawString(x, y, txt)

    def money(v):
        return "" if v is None else f"{v:,.2f}"

    line(f"E-invoice · {fmt}", size=9)
    y -= 26
    line(f["vendor_name"] or "(no seller name)", size=15, bold=True)
    y -= 16
    for t in (f.get("vendor_address"), f"VAT ID {f['vendor_vat_id']}" if f.get("vendor_vat_id") else None):
        if t:
            line(t, size=9)
            y -= 13
    y -= 14
    line("INVOICE", size=13, bold=True)
    y -= 18
    for k, v in (("Invoice No.", f.get("invoice_number")), ("Invoice Date", f.get("invoice_date")),
                 ("Due Date", f.get("due_date")), ("PO Number", f.get("po_number")), ("Bill To", f.get("customer_name"))):
        if v:
            line(f"{k}: {v}", size=10)
            y -= 14
    y -= 12
    cur = f.get("currency") or ""
    line("Description", bold=True, size=9)
    for x, t in ((360, "Qty"), (430, "Unit Price"), (480, "VAT %"), (W - 45, f"Amount {cur}")):
        line(t, right=x, bold=True, size=9)
    y -= 6
    c.line(45, y, W - 45, y)
    y -= 13
    for li in f.get("line_items") or []:
        if y < 150:
            c.showPage()
            y = H - 60
        line((li.get("description") or "")[:55], size=9)
        line("" if li.get("quantity") is None else f"{li['quantity']:g}", right=360, size=9)
        line(money(li.get("unit_price")), right=430, size=9)
        line("" if li.get("vat_rate") is None else f"{li['vat_rate']:g}", right=480, size=9)
        line(money(li.get("amount")), right=W - 45, size=9)
        y -= 13
    y -= 14
    for k, v, b in (("Subtotal", f.get("subtotal"), False), ("VAT", f.get("tax_amount"), False), ("Total", f.get("total"), True)):
        if v is not None:
            line(k, x=330, bold=b)
            line(f"{money(v)} {cur}", right=W - 45, bold=b)
            y -= 15
    y -= 18
    if f.get("vendor_iban"):
        line(f"IBAN: {f['vendor_iban']}", size=9)
        y -= 13
    if f.get("payment_reference"):
        line(f"Reference: {f['payment_reference']}", size=9)
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------- export: XRechnung 3.0 (UBL)
def to_xrechnung(d: dict, buyer_reference: str | None = None) -> str:
    """An approved invoice as XRechnung 3.0 UBL. Fields Docflow does not hold are omitted;
    run the KoSIT validator before sending it to a public-sector recipient."""
    cur = d.get("currency") or "EUR"

    def amt(tag, v):
        return f'<cbc:{tag} currencyID="{cur}">{(v or 0):.2f}</cbc:{tag}>'

    def e(v):
        return escape(str(v)) if v is not None else ""

    lines = []
    for i, li in enumerate(d.get("line_items") or [], 1):
        lines.append(
            f"""  <cac:InvoiceLine>
    <cbc:ID>{i}</cbc:ID>
    <cbc:InvoicedQuantity unitCode="C62">{(li.get("quantity") or 1):g}</cbc:InvoicedQuantity>
    {amt("LineExtensionAmount", li.get("amount"))}
    <cac:Item><cbc:Name>{e(li.get("description") or "Item")}</cbc:Name>
      <cac:ClassifiedTaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>{(li.get("vat_rate") or 0):g}</cbc:Percent>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:ClassifiedTaxCategory></cac:Item>
    <cac:Price>{amt("PriceAmount", li.get("unit_price") if li.get("unit_price") is not None else li.get("amount"))}</cac:Price>
  </cac:InvoiceLine>""")
    sub = d.get("subtotal") if d.get("subtotal") is not None else (d.get("total") or 0) - (d.get("tax_amount") or 0)
    iban = d.get("vendor_iban")
    pay = (f"""  <cac:PaymentMeans><cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>
    {f"<cbc:PaymentID>{e(d.get('payment_reference'))}</cbc:PaymentID>" if d.get("payment_reference") else ""}
    <cac:PayeeFinancialAccount><cbc:ID>{e(iban)}</cbc:ID></cac:PayeeFinancialAccount></cac:PaymentMeans>"""
           if iban else "")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<ubl:Invoice xmlns:ubl="{UBL_NS}"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</cbc:CustomizationID>
  <cbc:ProfileID>urn:fdc:peppol.eu:2017:poacc:billing:01:1.0</cbc:ProfileID>
  <cbc:ID>{e(d.get("invoice_number"))}</cbc:ID>
  <cbc:IssueDate>{e(d.get("invoice_date") or dt.date.today().isoformat())}</cbc:IssueDate>
  {f"<cbc:DueDate>{e(d['due_date'])}</cbc:DueDate>" if d.get("due_date") else ""}
  <cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>
  <cbc:DocumentCurrencyCode>{e(cur)}</cbc:DocumentCurrencyCode>
  <cbc:BuyerReference>{e(buyer_reference or d.get("po_number") or "n/a")}</cbc:BuyerReference>
  {f"<cac:OrderReference><cbc:ID>{e(d['po_number'])}</cbc:ID></cac:OrderReference>" if d.get("po_number") else ""}
  <cac:AccountingSupplierParty><cac:Party>
    <cac:PostalAddress><cbc:StreetName>{e(d.get("vendor_address"))}</cbc:StreetName><cac:Country><cbc:IdentificationCode>{e((d.get("vendor_vat_id") or "DE")[:2])}</cbc:IdentificationCode></cac:Country></cac:PostalAddress>
    {f"<cac:PartyTaxScheme><cbc:CompanyID>{e(d['vendor_vat_id'])}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>" if d.get("vendor_vat_id") else ""}
    <cac:PartyLegalEntity><cbc:RegistrationName>{e(d.get("vendor_name"))}</cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty><cac:Party>
    <cac:PartyLegalEntity><cbc:RegistrationName>{e(d.get("customer_name") or "")}</cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingCustomerParty>
{pay}
  <cac:TaxTotal>{amt("TaxAmount", d.get("tax_amount"))}</cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    {amt("LineExtensionAmount", sub)}
    {amt("TaxExclusiveAmount", sub)}
    {amt("TaxInclusiveAmount", d.get("total"))}
    {amt("PayableAmount", d.get("total"))}
  </cac:LegalMonetaryTotal>
{chr(10).join(lines)}
</ubl:Invoice>
"""
