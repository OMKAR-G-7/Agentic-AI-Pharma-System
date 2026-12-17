import sqlite3

from pathlib import Path
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


BASE_DIR = Path(__file__).resolve().parents[2]

DB_PATH = BASE_DIR / "data" / "pharmagent.db"

INVOICE_DIR = BASE_DIR / "data" / "invoices"

INVOICE_DIR.mkdir(parents=True, exist_ok=True)


# Use a Unicode-capable font on both Windows and Linux.
FONT_PATH = next(
    (str(path) for path in (
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    ) if path.is_file()),
    None,
)
if FONT_PATH is None:
    raise RuntimeError("Install Arial or DejaVu Sans for invoice generation.")

pdfmetrics.registerFont(
    TTFont("ArialUnicode", FONT_PATH)
)

pdfmetrics.registerFontFamily(
    "ArialUnicode",
    normal="ArialUnicode",
    bold="ArialUnicode",
    italic="ArialUnicode",
    boldItalic="ArialUnicode"
)


INVOICE_ELIGIBLE_STATUSES = {
    "PROCESSING",
    "PACKED",
    "DISPATCHED",
    "DELIVERED",
    "COMPLETED"
}


def generate_invoice(order_id: int):

    conn = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    conn.row_factory = sqlite3.Row

    try:

        cursor = conn.cursor()

        conn.execute("PRAGMA foreign_keys = ON")

        conn.execute("BEGIN IMMEDIATE")

        # ==========================================
        # FETCH ORDER
        # ==========================================

        cursor.execute("""
            SELECT
                o.order_id,
                o.customer_id,
                o.total_amount,
                o.order_status,
                c.full_name,
                c.email,
                c.phone

            FROM orders o

            JOIN customers c
                ON o.customer_id = c.customer_id

            WHERE o.order_id = ?
              AND c.role = 'CUSTOMER'
        """, (order_id,))

        order = cursor.fetchone()

        if not order:

            raise ValueError(
                "Order or registered customer not found."
            )

        # ==========================================
        # VALIDATE ORDER STATUS
        # ==========================================

        if order["order_status"] not in INVOICE_ELIGIBLE_STATUSES:

            raise ValueError(
                "Invoice requires successful order fulfillment."
            )

        # ==========================================
        # CHECK REFUNDS
        # ==========================================

        refund = conn.execute("""
            SELECT refund_id
            FROM refunds
            WHERE order_id = ?
        """, (order_id,)).fetchone()

        if refund:

            raise ValueError(
                "Invoice unavailable for refunded "
                "or refund-pending orders."
            )

        # ==========================================
        # FETCH ORDER ITEMS
        # ==========================================

        cursor.execute("""
            SELECT
                oi.product_name,
                oi.quantity,
                oi.unit_price

            FROM order_items oi

            WHERE oi.order_id = ?

            ORDER BY oi.order_item_id
        """, (order_id,))

        items = cursor.fetchall()

        if not items:

            raise ValueError(
                "Order contains no medicines."
            )

        # ==========================================
        # VERIFY PAYMENT
        # ==========================================

        payments = conn.execute("""
            SELECT
                razorpay_payment_id,
                amount,
                currency

            FROM payment_transactions

            WHERE order_id = ?
              AND payment_status = 'SUCCESS'
        """, (order_id,)).fetchall()

        if len(payments) != 1:

            raise ValueError(
                "Exactly one verified payment is required."
            )

        payment = payments[0]

        expected_amount = int(
            (
                Decimal(str(order["total_amount"])) * 100
            ).quantize(
                Decimal("1"),
                rounding=ROUND_HALF_UP
            )
        )

        if (
            not payment["razorpay_payment_id"]
            or payment["currency"] != "INR"
            or payment["amount"] != expected_amount
            or expected_amount <= 0
        ):

            raise ValueError(
                "Payment verification mismatch."
            )

        # Validate order item totals.

        calculated_total = Decimal("0")

        for item in items:

            quantity = item["quantity"]

            unit_price = Decimal(
                str(item["unit_price"])
            )

            if (
                type(quantity) is not int
                or quantity <= 0
                or not unit_price.is_finite()
                or unit_price < 0
            ):

                raise ValueError(
                    "Invalid order item quantity or price."
                )

            calculated_total += (
                unit_price * quantity
            )

        calculated_amount = int(
            (calculated_total * 100).quantize(
                Decimal("1"),
                rounding=ROUND_HALF_UP
            )
        )

        if calculated_amount != expected_amount:

            raise ValueError(
                "Order item total does not match payment."
            )

        # ==========================================
        # PREVENT DUPLICATE INVOICES
        # ==========================================

        invoice_number = f"PA-{order_id:06d}"

        pdf_path = INVOICE_DIR / f"{invoice_number}.pdf"

        existing = conn.execute("""
            SELECT
                invoice_number,
                customer_id,
                pdf_path

            FROM invoices

            WHERE order_id = ?
        """, (order_id,)).fetchone()

        if existing:

            if (
                existing["customer_id"] != order["customer_id"]
                or existing["invoice_number"] != invoice_number
            ):

                raise ValueError(
                    "Existing invoice requires manual review."
                )

            if (
                existing["pdf_path"]
                and Path(existing["pdf_path"]).resolve()
                    == pdf_path.resolve()
                and pdf_path.is_file()
                and pdf_path.stat().st_size > 0
            ):

                return {
                    "invoice_number": invoice_number,
                    "pdf_path": str(pdf_path),
                    "customer_email": order["email"],
                    "decision": "ALREADY_GENERATED"
                }

        # ==========================================
        # PDF STYLES
        # ==========================================

        styles = getSampleStyleSheet()

        styles["Title"].fontName = "ArialUnicode"

        styles["Heading2"].fontName = "ArialUnicode"

        styles["Normal"].fontName = "ArialUnicode"

        story = []

        # ==========================================
        # INVOICE HEADER
        # ==========================================

        story.append(
            Paragraph(
                "<b>PharmAgent</b>",
                styles["Title"]
            )
        )

        story.append(
            Paragraph(
                "Payment Invoice - TEST MODE",
                styles["Heading2"]
            )
        )

        story.append(
            Paragraph(
                "Academic demonstration only. "
                "Not a valid tax invoice.",
                styles["Normal"]
            )
        )

        story.append(
            Spacer(1, 10 * mm)
        )

        # ==========================================
        # CUSTOMER AND PAYMENT DETAILS
        # ==========================================

        details = [
            ["Invoice Number", invoice_number],
            ["Order ID", str(order_id)],
            ["Customer", order["full_name"]],
            ["Email", order["email"]],
            ["Phone", order["phone"]],
            [
                "Invoice Date",
                datetime.now().strftime("%d-%m-%Y %H:%M")
            ],
            ["Payment Status", "PAID - TEST MODE"],
            [
                "Transaction ID",
                payment["razorpay_payment_id"]
            ]
        ]

        details = [
            [
                label,
                Paragraph(
                    escape(str(value or "")),
                    styles["Normal"]
                )
            ]
            for label, value in details
        ]

        details_table = Table(
            details,
            colWidths=[45 * mm, 115 * mm]
        )

        details_table.setStyle(TableStyle([

            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),

            ("TOPPADDING", (0, 0), (-1, -1), 7),

            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),

            ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),

            ("FONTNAME", (0, 0), (-1, -1), "ArialUnicode"),

            ("VALIGN", (0, 0), (-1, -1), "TOP")

        ]))

        story.append(details_table)

        story.append(
            Spacer(1, 12 * mm)
        )

        # ==========================================
        # MEDICINE DETAILS
        # ==========================================

        item_data = [
            [
                "Medicine",
                "Quantity",
                "Unit Price (INR)",
                "Subtotal (INR)"
            ]
        ]

        for item in items:

            unit_price = Decimal(
                str(item["unit_price"])
            )

            quantity = item["quantity"]

            subtotal = unit_price * quantity

            item_data.append([

                Paragraph(
                    escape(item["product_name"]),
                    styles["Normal"]
                ),

                str(quantity),

                f"₹{unit_price:,.2f}",

                f"₹{subtotal:,.2f}"

            ])

        item_table = Table(

            item_data,

            colWidths=[
                65 * mm,
                25 * mm,
                35 * mm,
                35 * mm
            ],

            repeatRows=1
        )

        item_table.setStyle(TableStyle([

            (
                "BACKGROUND",
                (0, 0),
                (-1, 0),
                colors.HexColor("#16866b")
            ),

            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),

            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),

            ("TOPPADDING", (0, 0), (-1, -1), 7),

            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),

            ("ALIGN", (1, 1), (-1, -1), "RIGHT"),

            ("FONTNAME", (0, 0), (-1, -1), "ArialUnicode"),

            ("VALIGN", (0, 0), (-1, -1), "TOP")

        ]))

        story.append(item_table)

        story.append(
            Spacer(1, 10 * mm)
        )

        # ==========================================
        # TOTAL PAYMENT
        # ==========================================

        total_paid = Decimal(
            expected_amount
        ) / Decimal("100")

        story.append(
            Paragraph(
                f"<b>Total Paid: ₹{total_paid:,.2f}</b>",
                styles["Heading2"]
            )
        )

        story.append(
            Spacer(1, 15 * mm)
        )

        story.append(
            Paragraph(
                "Thank you for choosing PharmAgent.",
                styles["Normal"]
            )
        )

        # ==========================================
        # GENERATE PDF SAFELY
        # ==========================================

        temporary_path = INVOICE_DIR / (
            f"{invoice_number}-{uuid4().hex}.tmp"
        )

        try:

            document = SimpleDocTemplate(
                str(temporary_path),
                pagesize=A4
            )

            document.build(story)

            temporary_path.replace(pdf_path)

        finally:

            temporary_path.unlink(
                missing_ok=True
            )

        # ==========================================
        # SAVE INVOICE RECORD
        # ==========================================

        cursor.execute("""
            INSERT INTO invoices (
                order_id,
                customer_id,
                invoice_number,
                pdf_path
            )

            VALUES (?, ?, ?, ?)

            ON CONFLICT(order_id) DO UPDATE SET
                pdf_path = excluded.pdf_path
        """, (
            order_id,
            order["customer_id"],
            invoice_number,
            str(pdf_path)
        ))

        conn.commit()

        return {
            "invoice_number": invoice_number,
            "pdf_path": str(pdf_path),
            "customer_email": order["email"],
            "decision": "GENERATED"
        }

    except Exception:

        conn.rollback()

        raise

    finally:

        conn.close()