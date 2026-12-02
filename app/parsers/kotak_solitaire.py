"""Parser for Kotak Mahindra Bank Solitaire Business Credit Card statements
("Monthly statement for your Solitaire Business Credit Card X0670").

Layout differences from the Kotak Corporate statement:
  * dates are dd-Mon-yyyy, amounts have no ₹ sign and use Indian commas, "Cr" is a separate word
  * long descriptions wrap onto a second line (e.g. "EMI) (118.00 USD)")
  * foreign currency sits inside the description as "(118.00 USD)"
  * "(Convert To EMI)" is an offer label printed on many rows, not part of the merchant
Word x-positions keep the Spends Category column apart from the description.
"""
import re
from datetime import datetime

from .base import ParsedRow, ParsedStatement, StatementParser, money

DATE_RE = re.compile(r"^\d{2}-[A-Za-z]{3}-\d{4}$")
NUM_RE = re.compile(r"^[\d,]+\.\d{2}$")
FX_RE = re.compile(r"\(([\d,]+\.\d{2})\s+([A-Z]{3})\)")
EMI_RE = re.compile(r"\(Convert To EMI\)", re.I)


def _d(s: str):
    try:
        return datetime.strptime(s.strip(), "%d-%b-%Y").date()
    except ValueError:
        return None


def _num(text: str, label: str):
    m = re.search(re.escape(label) + r"\s+₹?\s*([\d,]+\.\d{2})", text)
    return money(m.group(1)) if m else None


def _lines(words, tol=3):
    """Group words into visual lines (words whose tops are within `tol` points)."""
    lines = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1]["top"] - w["top"]) <= tol:
            lines[-1]["words"].append(w)
        else:
            lines.append({"top": w["top"], "words": [w]})
    for ln in lines:
        ln["words"].sort(key=lambda w: w["x0"])
    return lines


class KotakSolitaireParser(StatementParser):
    bank = "Kotak Mahindra Bank"
    card_type = "Solitaire Business Credit Card"

    @classmethod
    def detect(cls, first_page_text: str) -> bool:
        t = first_page_text.lower()
        return ("kotak" in t and "solitaire business credit card" in t) or (
            "monthly statement for your" in t and "kotak" in t and "billing date" in t
        )

    def _header(self, text: str, st: ParsedStatement):
        first = next((l.strip() for l in text.splitlines() if l.strip()), "")
        name = first.split("Monthly statement")[0].strip()
        if name and not any(ch.isdigit() for ch in name) and len(name) <= 60:
            st.card_holder = name.title()
        m = re.search(r"Card\s+X+(\d{4})", text)
        if m:
            st.card_last4 = m.group(1)
        m = re.search(r"Billing Date\s+(\d{2}-[A-Za-z]{3}-\d{4})", text)
        if m:
            st.statement_date = _d(m.group(1))
        m = re.search(r"from\s+(\d{2}-[A-Za-z]{3}-\d{4})\s+to\s+(\d{2}-[A-Za-z]{3}-\d{4})", text)
        if m:
            st.period_start, st.period_end = _d(m.group(1)), _d(m.group(2))
        st.total_due = _num(text, "Total Amount Due (TAD)")
        purchases = _num(text, "Purchases made in this cycle")
        fees = _num(text, "Other fees & charges") or 0
        # reconciliation target = purchases + fees (refunds are netted inside purchases)
        st.purchases_total = round((purchases or 0) + fees, 2) if purchases is not None else None
        st.payments_total = _num(text, "Payments and Other Credits")

    def parse(self, pdf) -> ParsedStatement:
        st = ParsedStatement(self.bank, self.card_type, "", None, None, None, None, None, None)
        full_text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        self._header(full_text, st)

        cat_x, amt_x = 349.0, 480.0        # defaults, refined from the table header
        section, seq = "", 0
        last_top, last_page = None, None

        for page in pdf.pages:
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            for w in words:
                if w["text"] == "Category":
                    cat_x = w["x0"] - 35   # category text is centred, so start well left of the header
                if w["text"] == "Amount":
                    amt_x = w["x0"] - 12

            for ln in _lines(words):
                ws = ln["words"]
                texts = [w["text"] for w in ws]
                line_text = " ".join(texts)

                if not DATE_RE.match(texts[0]):
                    low = line_text.lower()
                    if low.startswith("payments and other credits"):
                        section = "Payments and Other Credits"
                    elif low.startswith("purchases made in this cycle"):
                        section = "Purchases"
                    elif low.startswith("other fees and charges"):
                        section = "Other Fees and Charges"
                    elif (
                        st.rows and last_page == page.page_number and last_top is not None
                        and 0 < ln["top"] - last_top <= 12 and ws[0]["x0"] < cat_x
                        and not any(NUM_RE.match(t) for t in texts)
                    ):
                        # wrapped second line of the previous transaction's description
                        extra = " ".join(w["text"] for w in ws if w["x0"] < cat_x)
                        r = st.rows[-1]
                        r.raw_description = f"{r.raw_description} {extra}".strip()
                        cat = " ".join(w["text"] for w in ws if cat_x <= w["x0"] < amt_x)
                        if cat and not r.spends_area:
                            r.spends_area = cat
                    continue

                amt_words = [w for w in ws if w["x0"] >= amt_x and NUM_RE.match(w["text"])]
                if not amt_words:
                    st.warnings.append(f"Skipped line without amount: {line_text}")
                    continue
                amount = money(amt_words[-1]["text"])
                is_credit = any(w["text"] == "Cr" for w in ws if w["x0"] >= amt_x)
                desc = " ".join(w["text"] for w in ws[1:] if w["x0"] < cat_x)
                spends = " ".join(w["text"] for w in ws if cat_x <= w["x0"] < amt_x)

                if "PAYMENT RECEIVED" in desc.upper():
                    ttype = "payment"
                elif section == "Other Fees and Charges":
                    ttype = "fee"
                elif is_credit:
                    ttype = "refund"
                else:
                    ttype = "purchase"

                seq += 1
                st.rows.append(ParsedRow(
                    seq=seq, txn_date=_d(texts[0]), raw_description=desc, amount=amount,
                    is_credit=is_credit, txn_type=ttype, section=section, spends_area=spends,
                ))
                last_top, last_page = ln["top"], page.page_number

        # tidy descriptions: pull out the foreign amount and the EMI offer label
        for r in st.rows:
            fx = FX_RE.search(r.raw_description)
            if fx:
                r.fx_amount = float(fx.group(1).replace(",", ""))
                r.fx_currency = fx.group(2)
            d = FX_RE.sub("", r.raw_description)
            d = EMI_RE.sub("", d)
            d = re.sub(r"\(Convert To\s*$", "", d).replace("(Convert To EMI", "")
            r.raw_description = re.sub(r"\s{2,}", " ", d).strip()

        if not st.statement_date and st.period_end:
            st.statement_date = st.period_end
        return st
