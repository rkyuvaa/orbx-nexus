"""
Reports API — all complex reporting queries for OrbX Nexus ERP.
All reports are filtered by financial year schema.
"""
from fastapi import APIRouter, Query
from sqlalchemy import text
from typing import Optional

from app.api.deps import CurrentUser, DBSession

router = APIRouter()


def s(fy: str) -> str:
    return f"fy_{fy}"


# ─────── Dashboard Summary ───────

@router.get("/dashboard-summary")
async def dashboard_summary(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027")
):
    schema = s(fy)
    today_result = await db.execute(
        text(
            f"SELECT "
            f"  (SELECT COUNT(*) FROM {schema}.vouchers WHERE voucher_date = CURRENT_DATE) AS today_vouchers,"
            f"  (SELECT COALESCE(SUM(COALESCE(pending_amount, total_amount)), 0) FROM {schema}.job_work_bills WHERE is_paid = FALSE) AS pending_bills,"
            f"  (SELECT COUNT(*) FROM {schema}.stock_inward WHERE is_completed = FALSE) AS pending_inward,"
            f"  (SELECT COALESCE(SUM(qty), 0) FROM ("
            f"     SELECT quantity AS qty FROM {schema}.stock_inward WHERE inward_date = CURRENT_DATE AND jsonb_array_length(COALESCE(items, '[]'::jsonb)) = 0"
            f"     UNION ALL "
            f"     SELECT (item->>'quantity')::numeric AS qty FROM {schema}.stock_inward, jsonb_array_elements(COALESCE(items, '[]'::jsonb)) AS item WHERE inward_date = CURRENT_DATE AND jsonb_array_length(COALESCE(items, '[]'::jsonb)) > 0"
            f"   ) t) AS today_production"
        )
    )
    row = today_result.mappings().one()

    process_flow_result = await db.execute(
        text(
            f"SELECT "
            f"  TO_CHAR(tx_date, 'DD-Mon') AS day_label, "
            f"  tx_date AS day_date, "
            f"  SUM(inward_qty) AS inward_qty, "
            f"  SUM(inward_weight) AS inward_weight, "
            f"  SUM(outward_qty) AS outward_qty, "
            f"  SUM(outward_weight) AS outward_weight "
            f"FROM ( "
            f"  SELECT si.inward_date AS tx_date, si.quantity AS inward_qty, COALESCE(NULLIF(si.total_weight, 0), si.weight, 0) AS inward_weight, 0 AS outward_qty, 0 AS outward_weight FROM {schema}.stock_inward si WHERE jsonb_array_length(COALESCE(si.items, '[]'::jsonb)) = 0 "
            f"  UNION ALL "
            f"  SELECT si.inward_date AS tx_date, COALESCE((item->>'quantity')::numeric, 0) AS inward_qty, COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS inward_weight, 0 AS outward_qty, 0 AS outward_weight FROM {schema}.stock_inward si, jsonb_array_elements(COALESCE(si.items, '[]'::jsonb)) AS item WHERE jsonb_array_length(COALESCE(si.items, '[]'::jsonb)) > 0 "
            f"  UNION ALL "
            f"  SELECT so.outward_date AS tx_date, 0 AS inward_qty, 0 AS inward_weight, so.quantity AS outward_qty, COALESCE(NULLIF(so.total_weight, 0), so.weight, 0) AS outward_weight FROM {schema}.stock_outward so WHERE jsonb_array_length(COALESCE(so.items, '[]'::jsonb)) = 0 "
            f"  UNION ALL "
            f"  SELECT so.outward_date AS tx_date, 0 AS inward_qty, 0 AS inward_weight, COALESCE((item->>'quantity')::numeric, 0) AS outward_qty, COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS outward_weight FROM {schema}.stock_outward so, jsonb_array_elements(COALESCE(so.items, '[]'::jsonb)) AS item WHERE jsonb_array_length(COALESCE(so.items, '[]'::jsonb)) > 0 "
            f") sub "
            f"WHERE tx_date >= CURRENT_DATE - INTERVAL '30 days' "
            f"GROUP BY 1, 2 ORDER BY 2 ASC"
        )
    )
    process_chart = [
        {
            "day": str(r["day_label"]),
            "inward_qty": float(r["inward_qty"] or 0),
            "inward_weight": float(r["inward_weight"] or 0),
            "outward_qty": float(r["outward_qty"] or 0),
            "outward_weight": float(r["outward_weight"] or 0),
        }
        for r in process_flow_result.mappings().all()
    ]

    # ── FY totals for performance rings ──
    fy_totals_result = await db.execute(
        text(
            f"SELECT "
            f"  (SELECT COALESCE(SUM(wt), 0) FROM ("
            f"     SELECT COALESCE(NULLIF(si.total_weight, 0), si.weight, 0) AS wt FROM {schema}.stock_inward si WHERE jsonb_array_length(COALESCE(si.items, '[]'::jsonb)) = 0 "
            f"     UNION ALL "
            f"     SELECT COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS wt FROM {schema}.stock_inward si, jsonb_array_elements(COALESCE(si.items, '[]'::jsonb)) AS item WHERE jsonb_array_length(COALESCE(si.items, '[]'::jsonb)) > 0"
            f"   ) ti) AS total_inward_weight,"
            f"  (SELECT COALESCE(SUM(wt), 0) FROM ("
            f"     SELECT COALESCE(NULLIF(so.total_weight, 0), so.weight, 0) AS wt FROM {schema}.stock_outward so WHERE jsonb_array_length(COALESCE(so.items, '[]'::jsonb)) = 0 "
            f"     UNION ALL "
            f"     SELECT COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS wt FROM {schema}.stock_outward so, jsonb_array_elements(COALESCE(so.items, '[]'::jsonb)) AS item WHERE jsonb_array_length(COALESCE(so.items, '[]'::jsonb)) > 0"
            f"   ) to_) AS total_outward_weight,"
            f"  (SELECT COALESCE(SUM(total_amount), 0) FROM {schema}.job_work_bills) AS total_invoiced,"
            f"  (SELECT COALESCE(SUM(COALESCE(paid_amount, 0)), 0) FROM {schema}.job_work_bills) AS total_collected"
        )
    )
    fy_totals = fy_totals_result.mappings().one()

    return {
        "today_vouchers": int(row["today_vouchers"] or 0),
        "pending_bills": float(row["pending_bills"] or 0),
        "pending_inward": int(row["pending_inward"] or 0),
        "today_production": float(row["today_production"] or 0),
        "process_chart": process_chart,
        "total_inward_weight": float(fy_totals["total_inward_weight"] or 0),
        "total_outward_weight": float(fy_totals["total_outward_weight"] or 0),
        "total_invoiced": float(fy_totals["total_invoiced"] or 0),
        "total_collected": float(fy_totals["total_collected"] or 0),
    }


# ─────── Dashboard Weekly Summary ───────

def _week_bounds() -> tuple[str, str]:
    """Return Monday and Sunday dates (ISO strings) for the current week."""
    from datetime import date, timedelta
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()


def _sum_qty_weight(schema: str, table: str, date_col: str, fd: str, td: str) -> tuple[float, float]:
    """Sum qty and weight (from items JSONB or top-level columns) for a table over a date range."""
    return (
        f"(SELECT COALESCE(SUM(COALESCE(qty, 0)), 0) FROM ("
        f"  SELECT quantity AS qty FROM {schema}.{table} WHERE {date_col} >= :fd AND {date_col} <= :td AND jsonb_array_length(COALESCE(items, '[]'::jsonb)) = 0"
        f"  UNION ALL "
        f"  SELECT (item->>'quantity')::numeric AS qty FROM {schema}.{table}, jsonb_array_elements(COALESCE(items, '[]'::jsonb)) AS item WHERE {date_col} >= :fd AND {date_col} <= :td AND jsonb_array_length(COALESCE(items, '[]'::jsonb)) > 0"
        f") t1),"
        f"(SELECT COALESCE(SUM(COALESCE(wt, 0)), 0) FROM ("
        f"  SELECT COALESCE(NULLIF(total_weight, 0), weight, 0) AS wt FROM {schema}.{table} WHERE {date_col} >= :fd AND {date_col} <= :td AND jsonb_array_length(COALESCE(items, '[]'::jsonb)) = 0"
        f"  UNION ALL "
        f"  SELECT COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS wt FROM {schema}.{table}, jsonb_array_elements(COALESCE(items, '[]'::jsonb)) AS item WHERE {date_col} >= :fd AND {date_col} <= :td AND jsonb_array_length(COALESCE(items, '[]'::jsonb)) > 0"
        f") t2)"
    )


@router.get("/dashboard-weekly")
async def dashboard_weekly(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027")
):
    schema = s(fy)
    fd, td = _week_bounds()

    # ── Current week inward (qty + weight) ──
    inw_qty_sql, inw_wt_sql = _sum_qty_weight(schema, "stock_inward", "inward_date", fd, td)
    inward_result = await db.execute(
        text(f"SELECT {inw_qty_sql} {inw_wt_sql}"),
        {"fd": fd, "td": td},
    )
    inward_row = inward_result.mappings().one()

    # ── Current week outward (qty + weight) ──
    out_qty_sql, out_wt_sql = _sum_qty_weight(schema, "stock_outward", "outward_date", fd, td)
    outward_result = await db.execute(
        text(f"SELECT {out_qty_sql} {out_wt_sql}"),
        {"fd": fd, "td": td},
    )
    outward_row = outward_result.mappings().one()

    # ── Current week purchases (job work bills total_amount) ──
    purchase_result = await db.execute(
        text(
            f"SELECT COALESCE(SUM(total_amount), 0) AS purchase_total "
            f"FROM {schema}.job_work_bills WHERE bill_date >= :fd AND bill_date <= :td"
        ),
        {"fd": fd, "td": td},
    )
    purchase_row = purchase_result.mappings().one()

    # ── Contractor performance this week (top contractors by bill amount) ──
    contractor_result = await db.execute(
        text(
            f"SELECT l.id AS ledger_id, l.name AS contractor_name, "
            f"       COUNT(jwb.id) AS bill_count, "
            f"       COALESCE(SUM(jwb.total_amount), 0) AS total_amount "
            f"FROM {schema}.job_work_bills jwb "
            f"LEFT JOIN master.ledgers l ON l.id = jwb.ledger_id "
            f"WHERE jwb.bill_date >= :fd AND jwb.bill_date <= :td "
            f"GROUP BY l.id, l.name "
            f"ORDER BY total_amount DESC "
            f"LIMIT 5"
        ),
        {"fd": fd, "td": td},
    )
    contractor_performance = [
        {
            "ledger_id": r["ledger_id"],
            "contractor_name": r["contractor_name"] or "Unknown",
            "bill_count": int(r["bill_count"] or 0),
            "total_amount": float(r["total_amount"] or 0),
        }
        for r in contractor_result.mappings().all()
    ]

    # ── Weekly trend: last 4 weeks of inward/outward/purchases ──
    trend_result = await db.execute(
        text(
            f"WITH weeks AS ("
            f"  SELECT generate_series(0, 3) AS offset"
            f"), inward_weekly AS ("
            f"  SELECT EXTRACT(WEEK FROM inward_date) AS wk, "
            f"         SUM(quantity) AS inward_qty, "
            f"         SUM(COALESCE(NULLIF(total_weight, 0), weight, 0)) AS inward_weight "
            f"  FROM {schema}.stock_inward "
            f"  WHERE inward_date >= CURRENT_DATE - INTERVAL '28 days' "
            f"  GROUP BY 1"
            f"), outward_weekly AS ("
            f"  SELECT EXTRACT(WEEK FROM outward_date) AS wk, "
            f"         SUM(quantity) AS outward_qty, "
            f"         SUM(COALESCE(NULLIF(total_weight, 0), weight, 0)) AS outward_weight "
            f"  FROM {schema}.stock_outward "
            f"  WHERE outward_date >= CURRENT_DATE - INTERVAL '28 days' "
            f"  GROUP BY 1"
            f"), purchase_weekly AS ("
            f"  SELECT EXTRACT(WEEK FROM bill_date) AS wk, "
            f"         SUM(total_amount) AS purchase_total "
            f"  FROM {schema}.job_work_bills "
            f"  WHERE bill_date >= CURRENT_DATE - INTERVAL '28 days' "
            f"  GROUP BY 1"
            f")"
            f"SELECT w.offset, "
            f"       COALESCE(iw.inward_qty, 0) AS inward_qty, "
            f"       COALESCE(iw.inward_weight, 0) AS inward_weight, "
            f"       COALESCE(ow.outward_qty, 0) AS outward_qty, "
            f"       COALESCE(ow.outward_weight, 0) AS outward_weight, "
            f"       COALESCE(pw.purchase_total, 0) AS purchase_total "
            f"FROM weeks w "
            f"LEFT JOIN inward_weekly iw ON iw.wk = EXTRACT(WEEK FROM CURRENT_DATE - (w.offset * INTERVAL '7 days')) "
            f"LEFT JOIN outward_weekly ow ON ow.wk = EXTRACT(WEEK FROM CURRENT_DATE - (w.offset * INTERVAL '7 days')) "
            f"LEFT JOIN purchase_weekly pw ON pw.wk = EXTRACT(WEEK FROM CURRENT_DATE - (w.offset * INTERVAL '7 days')) "
            f"ORDER BY w.offset DESC"
        )
    )
    weekly_trend = [
        {
            "week_offset": int(r["week_offset"]),
            "label": f"Week {-int(r['week_offset'])}",
            "inward_qty": float(r["inward_qty"] or 0),
            "inward_weight": float(r["inward_weight"] or 0),
            "outward_qty": float(r["outward_qty"] or 0),
            "outward_weight": float(r["outward_weight"] or 0),
            "purchase_total": float(r["purchase_total"] or 0),
        }
        for r in trend_result.mappings().all()
    ]

    return {
        "week_start": fd,
        "week_end": td,
        "inward_qty": float(inward_row[0] or 0),
        "inward_weight": float(inward_row[1] or 0),
        "outward_qty": float(outward_row[0] or 0),
        "outward_weight": float(outward_row[1] or 0),
        "purchase_total": float(purchase_row["purchase_total"] or 0),
        "contractor_performance": contractor_performance,
        "weekly_trend": weekly_trend,
    }


# ─────── Day Book ───────

def _norm_date(d_str: str | None) -> str | None:
    if not d_str:
        return None
    d_str = str(d_str).strip()
    if not d_str:
        return None
    if "-" in d_str:
        parts = d_str.split("-")
        if len(parts) == 3:
            if len(parts[0]) == 2 and len(parts[2]) == 4:
                return f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
            elif len(parts[0]) == 4:
                return f"{parts[0]}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
    elif "/" in d_str:
        parts = d_str.split("/")
        if len(parts) == 3:
            if len(parts[0]) == 2 and len(parts[2]) == 4:
                return f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
            elif len(parts[0]) == 4:
                return f"{parts[0]}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
    return d_str


@router.get("/day-book")
async def day_book(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    from_date: str = Query(default=None), to_date: str = Query(default=None)
):
    schema = s(fy)
    fd = _norm_date(from_date)
    td = _norm_date(to_date)

    entries = []

    conds_mov = []
    params = {}
    if fd:
        conds_mov.append("m.movement_date >= CAST(:fd AS date)")
        params["fd"] = fd
    if td:
        conds_mov.append("m.movement_date <= CAST(:td AS date)")
        params["td"] = td

    where_mov = ("WHERE " + " AND ".join(conds_mov)) if conds_mov else ""

    # 1. Stock Movements (Inward Purchase & Outward)
    try:
        res_movements = await db.execute(
            text(
                f"SELECT m.id, m.movement_date::text AS voucher_date, m.movement_no AS voucher_no, "
                f"CASE WHEN m.movement_type = 'Inward' THEN 'Purchase' ELSE 'Outward' END AS voucher_type, "
                f"COALESCE(l.name, 'Unassigned Ledger') AS ledger_name, m.amount, "
                f"COALESCE(si.name, m.movement_no) AS narration, "
                f"CASE WHEN m.movement_type = 'Inward' THEN 0 ELSE m.amount END AS dr_amount, "
                f"CASE WHEN m.movement_type = 'Inward' THEN m.amount ELSE 0 END AS cr_amount, "
                f"m.paid_amount, m.payment_date::text AS payment_date, m.payment_mode, m.payment_notes "
                f"FROM {schema}.stock_item_movements m "
                f"LEFT JOIN master.ledgers l ON l.id = m.ledger_id "
                f"LEFT JOIN master.stock_items si ON si.id = m.stock_item_id "
                f"{where_mov} "
                f"ORDER BY m.movement_date, m.id"
            ),
            params
        )
        for r in res_movements.mappings().all():
            d = dict(r)
            entries.append({
                "id": f"mov-{d['id']}",
                "voucher_date": d["voucher_date"],
                "voucher_no": d["voucher_no"],
                "voucher_type": d["voucher_type"],
                "ledger_name": d["ledger_name"],
                "particulars": d["narration"],
                "dr_amount": float(d["dr_amount"] or 0),
                "cr_amount": float(d["cr_amount"] or 0),
                "amount": float(d["amount"] or 0),
                "narration": d["narration"] or "",
            })

            # Add Supplier Payment entry if paid_amount > 0 and payment date is in range
            paid_amt = float(d["paid_amount"] or 0)
            p_date = d["payment_date"] or d["voucher_date"]
            if paid_amt > 0:
                in_range = True
                if fd and p_date < fd:
                    in_range = False
                if td and p_date > td:
                    in_range = False
                if in_range:
                    pmode = d["payment_mode"] or "Direct Payment"
                    pnotes = f" ({d['payment_notes']})" if d["payment_notes"] else ""
                    entries.append({
                        "id": f"pay-{d['id']}",
                        "voucher_date": p_date,
                        "voucher_no": f"PAY-{d['voucher_no']}",
                        "voucher_type": "Payment",
                        "ledger_name": d["ledger_name"],
                        "particulars": f"Payment via {pmode}{pnotes}",
                        "dr_amount": paid_amt,
                        "cr_amount": 0.0,
                        "amount": paid_amt,
                        "narration": f"Payment against {d['voucher_no']} ({pmode})",
                    })
    except Exception as e:
        print("Daybook error movements:", e)

    # 2. Vouchers (Payment, Receipt, Contra, Journal, Misc. Expenses)
    conds_v = []
    if fd:
        conds_v.append("v.voucher_date >= CAST(:fd AS date)")
    if td:
        conds_v.append("v.voucher_date <= CAST(:td AS date)")
    where_v = ("WHERE " + " AND ".join(conds_v)) if conds_v else ""

    try:
        res_vouchers = await db.execute(
            text(
                f"SELECT v.id, v.voucher_date::text, v.voucher_no, v.voucher_type, "
                f"COALESCE(l.name, 'General Ledger') AS ledger_name, v.amount, v.narration "
                f"FROM {schema}.vouchers v "
                f"LEFT JOIN master.ledgers l ON l.id = v.ledger_id "
                f"{where_v} "
                f"ORDER BY v.voucher_date, v.id"
            ),
            params
        )
        for r in res_vouchers.mappings().all():
            d = dict(r)
            vtype = d["voucher_type"]
            amt = float(d["amount"] or 0)
            dr = amt if vtype in ("Payment", "Misc. Expenses", "Contra") else 0.0
            cr = amt if vtype in ("Receipt", "Purchase", "Journal") else 0.0
            entries.append({
                "id": f"vouch-{d['id']}",
                "voucher_date": d["voucher_date"],
                "voucher_no": d["voucher_no"],
                "voucher_type": vtype,
                "ledger_name": d["ledger_name"],
                "particulars": d["narration"] or vtype,
                "dr_amount": dr,
                "cr_amount": cr,
                "amount": amt,
                "narration": d["narration"] or "",
            })
    except Exception as e:
        print("Daybook error vouchers:", e)

    # 3. Labour Bills
    conds_lb = []
    if fd:
        conds_lb.append("lb.bill_date >= CAST(:fd AS date)")
    if td:
        conds_lb.append("lb.bill_date <= CAST(:td AS date)")
    where_lb = ("WHERE " + " AND ".join(conds_lb)) if conds_lb else ""

    try:
        res_labour = await db.execute(
            text(
                f"SELECT lb.id, lb.bill_date::text AS voucher_date, lb.bill_no AS voucher_no, "
                f"'Labour Bill' AS voucher_type, COALESCE(l.name, 'Labour Party') AS ledger_name, "
                f"lb.total_amount AS amount, lb.notes AS narration "
                f"FROM {schema}.labour_bills lb "
                f"LEFT JOIN master.ledgers l ON l.id = lb.ledger_id "
                f"{where_lb} "
                f"ORDER BY lb.bill_date, lb.id"
            ),
            params
        )
        for r in res_labour.mappings().all():
            d = dict(r)
            amt = float(d["amount"] or 0)
            entries.append({
                "id": f"lb-{d['id']}",
                "voucher_date": d["voucher_date"],
                "voucher_no": d["voucher_no"],
                "voucher_type": "Labour Bill",
                "ledger_name": d["ledger_name"],
                "particulars": d["narration"] or "Labour Bill Entry",
                "dr_amount": 0.0,
                "cr_amount": amt,
                "amount": amt,
                "narration": d["narration"] or "",
            })
    except Exception as e:
        print("Daybook error labour:", e)

    # Sort all combined day book entries chronologically by voucher_date
    entries.sort(key=lambda x: (x["voucher_date"], str(x["id"])))

    return entries


# ─────── Ledger Account ───────

@router.get("/ledger-account")
async def ledger_account(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    ledger_id: int = Query(...), from_date: str = Query(...), to_date: str = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT v.voucher_date::text, v.voucher_no, v.voucher_type, "
            f"vl.dr_amount, vl.cr_amount, vl.narration "
            f"FROM {schema}.voucher_lines vl "
            f"JOIN {schema}.vouchers v ON v.id = vl.voucher_id "
            f"WHERE vl.ledger_id = :lid AND v.voucher_date BETWEEN :fd AND :td "
            f"ORDER BY v.voucher_date, v.id"
        ),
        {"lid": ledger_id, "fd": from_date, "td": to_date}
    )
    rows = [dict(r) for r in result.mappings().all()]
    total_dr = sum(float(r["dr_amount"] or 0) for r in rows)
    total_cr = sum(float(r["cr_amount"] or 0) for r in rows)
    return {"entries": rows, "total_dr": total_dr, "total_cr": total_cr, "balance": total_dr - total_cr}


# ─────── Inward Register ───────

@router.get("/inward-register")
async def inward_register(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    from_date: str = Query(...), to_date: str = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT si.id, si.inward_date::text, si.inward_no, "
            f"l.name AS ledger, COALESCE(NULLIF(si.serial_no, ''), '-') AS ref_no, "
            f"si.quantity, si.total_weight, si.is_completed "
            f"FROM {schema}.stock_inward si "
            f"LEFT JOIN master.ledgers l ON l.id = si.ledger_id "
            f"WHERE si.inward_date BETWEEN :fd AND :td ORDER BY si.inward_date, si.id"
        ),
        {"fd": from_date, "td": to_date}
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Outward Register ───────

@router.get("/outward-register")
async def outward_register(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    from_date: str = Query(...), to_date: str = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT so.id, so.outward_date::text, so.outward_no, "
            f"l.name AS ledger, "
            f"COALESCE("
            f"  (SELECT string_agg(COALESCE(NULLIF(si.serial_no, ''), si.inward_no), ', ' ORDER BY si.id) "
            f"   FROM {schema}.stock_inward si "
            f"   WHERE si.id IN (SELECT jsonb_array_elements_text(so.inward_ids)::int)), "
            f"  COALESCE(NULLIF(so.ref_no, ''), NULLIF(so.serial_no, ''), '-')"
            f") AS ref_no, "
            f"so.quantity, so.total_weight "
            f"FROM {schema}.stock_outward so "
            f"LEFT JOIN master.ledgers l ON l.id = so.ledger_id "
            f"WHERE so.outward_date BETWEEN :fd AND :td ORDER BY so.outward_date, so.id"
        ),
        {"fd": from_date, "td": to_date}
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Labour Bill Register ───────

@router.get("/labour-bill-register")
async def labour_bill_register(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    from_date: str = Query(...), to_date: str = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT lb.id, lb.bill_date::text, lb.bill_no, l.name AS ledger, "
            f"p.name AS product, pr.name AS process, lb.quantity, lb.rate, lb.amount, "
            f"lb.gst_percent, lb.gst_amount, lb.total_amount, lb.is_paid, lb.payment_date::text "
            f"FROM {schema}.labour_bills lb "
            f"LEFT JOIN master.ledgers l ON l.id = lb.ledger_id "
            f"LEFT JOIN master.products p ON p.id = lb.product_id "
            f"LEFT JOIN master.processes pr ON pr.id = lb.process_id "
            f"WHERE lb.bill_date BETWEEN :fd AND :td ORDER BY lb.bill_date, lb.id"
        ),
        {"fd": from_date, "td": to_date}
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Trial Balance ───────

@router.get("/trial-balance")
async def trial_balance(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    as_of_date: str = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT l.id, l.name AS ledger, lg.name AS grp, "
            f"l.opening_balance, l.balance_type AS ob_type, "
            f"COALESCE(SUM(vl.dr_amount), 0) AS total_dr, "
            f"COALESCE(SUM(vl.cr_amount), 0) AS total_cr "
            f"FROM master.ledgers l "
            f"LEFT JOIN master.ledger_groups lg ON lg.id = l.group_id "
            f"LEFT JOIN {schema}.voucher_lines vl ON vl.ledger_id = l.id "
            f"LEFT JOIN {schema}.vouchers v ON v.id = vl.voucher_id AND v.voucher_date <= :aod "
            f"WHERE l.is_active = TRUE "
            f"GROUP BY l.id, l.name, lg.name, l.opening_balance, l.balance_type "
            f"ORDER BY lg.name, l.name"
        ),
        {"aod": as_of_date}
    )
    rows = []
    for r in result.mappings().all():
        ob = float(r["opening_balance"] or 0)
        dr = float(r["total_dr"] or 0) + (ob if r["ob_type"] == "Dr" else 0)
        cr = float(r["total_cr"] or 0) + (ob if r["ob_type"] == "Cr" else 0)
        rows.append({**dict(r), "closing_dr": dr if dr > cr else 0, "closing_cr": cr if cr > dr else 0})
    return rows


# ─────── Stock in Hand ───────

@router.get("/stock-in-hand")
async def stock_in_hand(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    as_of_date: str = Query(...),
    ledger_id: Optional[int] = Query(default=None)
):
    from app.services.inventory_service import get_stock_in_hand_report
    schema = s(fy)
    return await get_stock_in_hand_report(
        db=db,
        schema=schema,
        as_of_date=as_of_date,
        ledger_id=ledger_id
    )



@router.get("/item-movement-ledger")
async def item_movement_ledger(
    current_user: CurrentUser,
    db: DBSession,
    fy: str = Query(default="2026_2027"),
    product_id: Optional[int] = Query(default=None),
    ledger_id: Optional[int] = Query(default=None),
    from_date: Optional[str] = Query(default=None),
    to_date: Optional[str] = Query(default=None),
):
    import json
    schema = s(fy)

    ledgers_res = await db.execute(text("SELECT id, name FROM master.ledgers"))
    ledger_map = {r["id"]: r["name"] for r in ledgers_res.mappings().all()}

    products_res = await db.execute(text("SELECT id, name, weight FROM master.products"))
    product_map = {r["id"]: {"name": r["name"], "weight": float(r["weight"] or 0)} for r in products_res.mappings().all()}

    inw_conds = ["1=1"]
    inw_params: dict = {}
    if from_date:
        inw_conds.append("si.inward_date >= :fd")
        inw_params["fd"] = from_date
    if to_date:
        inw_conds.append("si.inward_date <= :td")
        inw_params["td"] = to_date
    if ledger_id and ledger_id > 0:
        inw_conds.append("si.ledger_id = :lid")
        inw_params["lid"] = ledger_id

    inward_res = await db.execute(
        text(f"SELECT * FROM {schema}.stock_inward si WHERE {' AND '.join(inw_conds)} ORDER BY si.inward_date ASC, si.id ASC"),
        inw_params
    )
    inward_rows = inward_res.mappings().all()

    out_conds = ["1=1"]
    out_params: dict = {}
    if from_date:
        out_conds.append("so.outward_date >= :fd")
        out_params["fd"] = from_date
    if to_date:
        out_conds.append("so.outward_date <= :td")
        out_params["td"] = to_date
    if ledger_id and ledger_id > 0:
        out_conds.append("so.ledger_id = :lid")
        out_params["lid"] = ledger_id

    outward_res = await db.execute(
        text(f"SELECT * FROM {schema}.stock_outward so WHERE {' AND '.join(out_conds)} ORDER BY so.outward_date ASC, so.id ASC"),
        out_params
    )
    outward_rows = outward_res.mappings().all()

    movements = []

    for si in inward_rows:
        si_dict = dict(si)
        lid = si_dict.get("ledger_id")
        party_name = ledger_map.get(lid, "Unknown Supplier")
        raw_items = si_dict.get("items")
        if isinstance(raw_items, str):
            try: raw_items = json.loads(raw_items)
            except Exception: raw_items = []

        unrolled = []
        if raw_items and isinstance(raw_items, list) and len(raw_items) > 0:
            for it in raw_items:
                unrolled.append({
                    "product_id": it.get("product_id"),
                    "quantity": float(it.get("quantity") or 0),
                    "weight": float(it.get("weight") or 0),
                })
        else:
            if si_dict.get("product_id") or float(si_dict.get("quantity") or 0) > 0:
                unrolled.append({
                    "product_id": si_dict.get("product_id"),
                    "quantity": float(si_dict.get("quantity") or 0),
                    "weight": float(si_dict.get("weight") or 0),
                })

        for it in unrolled:
            p_id = it["product_id"]
            if not p_id:
                continue
            p_id = int(p_id)
            if product_id and product_id > 0 and p_id != product_id:
                continue
            p_info = product_map.get(p_id, {"name": f"Product #{p_id}", "weight": 0.0})
            qty = it["quantity"]
            unit_wt = it["weight"] or p_info["weight"]
            tot_wt = it.get("total_weight") if it.get("total_weight", 0) > 0 else (qty * unit_wt)
            movements.append({
                "id": si_dict["id"],
                "inward_id": si_dict["id"],
                "date": str(si_dict["inward_date"]),
                "type": "Inward",
                "voucher_no": si_dict["inward_no"],
                "ref_no": si_dict.get("ref_no") or si_dict.get("serial_no") or "-",
                "party_name": party_name,
                "product_id": p_id,
                "product_name": p_info["name"],
                "inward_qty": qty,
                "inward_weight": tot_wt,
                "outward_qty": 0.0,
                "outward_weight": 0.0,
                "unit_weight": unit_wt,
                "sort_key": f"{si_dict['inward_date']}_0_{si_dict['inward_no']}"
            })

    for so in outward_rows:
        so_dict = dict(so)
        lid = so_dict.get("ledger_id")
        party_name = ledger_map.get(lid, "Unknown Supplier")
        so_inw_id = so_dict.get("inward_id")
        so_inw_ids = so_dict.get("inward_ids")
        if isinstance(so_inw_ids, str):
            try: so_inw_ids = json.loads(so_inw_ids)
            except Exception: so_inw_ids = []
        if not isinstance(so_inw_ids, list):
            so_inw_ids = []
        if so_inw_id and so_inw_id not in so_inw_ids:
            so_inw_ids.append(so_inw_id)

        raw_items = so_dict.get("items")
        if isinstance(raw_items, str):
            try: raw_items = json.loads(raw_items)
            except Exception: raw_items = []

        unrolled = []
        if raw_items and isinstance(raw_items, list) and len(raw_items) > 0:
            for it in raw_items:
                unrolled.append({
                    "product_id": it.get("product_id") or so_dict.get("product_id"),
                    "quantity": float(it.get("quantity") or 0),
                    "weight": float(it.get("weight") or 0),
                    "total_weight": float(it.get("total_weight") or 0),
                    "inward_id": it.get("inward_id") or so_inw_id,
                    "ref_no": it.get("ref_no") or so_dict.get("ref_no") or so_dict.get("serial_no") or "-",
                })
        else:
            if so_dict.get("product_id") or float(so_dict.get("quantity") or 0) > 0:
                unrolled.append({
                    "product_id": so_dict.get("product_id"),
                    "quantity": float(so_dict.get("quantity") or 0),
                    "weight": float(so_dict.get("weight") or 0),
                    "total_weight": float(so_dict.get("total_weight") or 0),
                    "inward_id": so_inw_id,
                    "ref_no": so_dict.get("ref_no") or so_dict.get("serial_no") or "-",
                })

        for it in unrolled:
            p_id = it["product_id"]
            if not p_id:
                continue
            p_id = int(p_id)
            if product_id and product_id > 0 and p_id != product_id:
                continue
            p_info = product_map.get(p_id, {"name": f"Product #{p_id}", "weight": 0.0})
            qty = it["quantity"]
            unit_wt = it["weight"] or p_info["weight"]
            tot_wt = it.get("total_weight") if it.get("total_weight", 0) > 0 else (qty * unit_wt)
            movements.append({
                "id": so_dict["id"],
                "inward_id": it.get("inward_id") or so_inw_id,
                "inward_ids": so_inw_ids,
                "date": str(so_dict["outward_date"]),
                "type": "Outward",
                "voucher_no": so_dict["outward_no"],
                "ref_no": it.get("ref_no") or so_dict.get("ref_no") or so_dict.get("serial_no") or "-",
                "party_name": party_name,
                "product_id": p_id,
                "product_name": p_info["name"],
                "inward_qty": 0.0,
                "inward_weight": 0.0,
                "outward_qty": qty,
                "outward_weight": tot_wt,
                "unit_weight": unit_wt,
                "sort_key": f"{so_dict['outward_date']}_1_{so_dict['outward_no']}"
            })

    movements.sort(key=lambda x: x["sort_key"])

    running_qty = 0.0
    running_weight = 0.0
    total_in_qty = 0.0
    total_in_wt = 0.0
    total_out_qty = 0.0
    total_out_wt = 0.0

    for m in movements:
        in_q = m["inward_qty"]
        in_w = m["inward_weight"]
        out_q = m["outward_qty"]
        out_w = m["outward_weight"]

        total_in_qty += in_q
        total_in_wt += in_w
        total_out_qty += out_q
        total_out_wt += out_w

        running_qty += (in_q - out_q)
        running_weight += (in_w - out_w)

        m["running_balance_qty"] = max(0.0, running_qty)
        m["running_balance_weight"] = max(0.0, running_weight)

    # ── Grouped Inward and Outward Details for Side-by-Side Ledger ──
    inward_records = []
    for si in inward_rows:
        si_dict = dict(si)
        inw_id = si_dict["id"]
        inw_no = si_dict["inward_no"]
        inw_date = str(si_dict["inward_date"])
        inw_ref = (si_dict.get("ref_no") or si_dict.get("serial_no") or "-").strip()
        lid = si_dict.get("ledger_id")
        party = ledger_map.get(lid, "Unknown Supplier")

        raw_items = si_dict.get("items")
        if isinstance(raw_items, str):
            try: raw_items = json.loads(raw_items)
            except Exception: raw_items = []

        unrolled = []
        if raw_items and isinstance(raw_items, list) and len(raw_items) > 0:
            for it in raw_items:
                unrolled.append({
                    "product_id": it.get("product_id"),
                    "quantity": float(it.get("quantity") or 0),
                    "weight": float(it.get("weight") or 0),
                    "total_weight": float(it.get("total_weight") or 0),
                })
        else:
            if si_dict.get("product_id") or float(si_dict.get("quantity") or 0) > 0:
                unrolled.append({
                    "product_id": si_dict.get("product_id"),
                    "quantity": float(si_dict.get("quantity") or 0),
                    "weight": float(si_dict.get("weight") or 0),
                    "total_weight": float(si_dict.get("total_weight") or 0),
                })

        for it in unrolled:
            p_id = it.get("product_id")
            if not p_id:
                continue
            p_id = int(p_id)
            if product_id and product_id > 0 and p_id != product_id:
                continue
            p_info = product_map.get(p_id, {"name": f"Product #{p_id}", "weight": 0.0})
            qty = it["quantity"]
            unit_wt = it["weight"] or p_info["weight"]
            tot_wt = it.get("total_weight") if it.get("total_weight", 0) > 0 else (qty * unit_wt)

            inward_records.append({
                "inward_id": inw_id,
                "ref_no": inw_ref,
                "voucher_no": inw_no,
                "date": inw_date,
                "ledger_id": lid,
                "party_name": party,
                "product_id": p_id,
                "product_name": p_info["name"],
                "inward_qty": qty,
                "inward_weight": tot_wt,
                "unit_weight": unit_wt,
                "unallocated_qty": qty,
                "outward_transactions": [],
            })

    outward_records = []
    for so in outward_rows:
        so_dict = dict(so)
        so_id = so_dict["id"]
        so_no = so_dict["outward_no"]
        so_date = str(so_dict["outward_date"])
        so_ref = (so_dict.get("ref_no") or so_dict.get("serial_no") or "-").strip()
        so_inw_id = so_dict.get("inward_id")
        so_inw_ids = so_dict.get("inward_ids")
        if isinstance(so_inw_ids, str):
            try: so_inw_ids = json.loads(so_inw_ids)
            except Exception: so_inw_ids = []
        if not isinstance(so_inw_ids, list):
            so_inw_ids = []
        if so_inw_id and so_inw_id not in so_inw_ids:
            so_inw_ids.append(so_inw_id)

        lid = so_dict.get("ledger_id")
        party = ledger_map.get(lid, "Unknown Supplier")

        raw_items = so_dict.get("items")
        if isinstance(raw_items, str):
            try: raw_items = json.loads(raw_items)
            except Exception: raw_items = []

        unrolled = []
        if raw_items and isinstance(raw_items, list) and len(raw_items) > 0:
            for it in raw_items:
                unrolled.append({
                    "product_id": it.get("product_id") or so_dict.get("product_id"),
                    "quantity": float(it.get("quantity") or 0),
                    "weight": float(it.get("weight") or 0),
                    "total_weight": float(it.get("total_weight") or 0),
                    "inward_id": it.get("inward_id") or so_inw_id,
                    "ref_no": it.get("ref_no") or so_ref,
                })
        else:
            if so_dict.get("product_id") or float(so_dict.get("quantity") or 0) > 0:
                unrolled.append({
                    "product_id": so_dict.get("product_id"),
                    "quantity": float(so_dict.get("quantity") or 0),
                    "weight": float(so_dict.get("weight") or 0),
                    "total_weight": float(so_dict.get("total_weight") or 0),
                    "inward_id": so_inw_id,
                    "ref_no": so_ref,
                })

        for it in unrolled:
            p_id = it.get("product_id")
            if not p_id:
                continue
            p_id = int(p_id)
            if product_id and product_id > 0 and p_id != product_id:
                continue
            p_info = product_map.get(p_id, {"name": f"Product #{p_id}", "weight": 0.0})
            qty = it["quantity"]
            unit_wt = it["weight"] or p_info["weight"]
            tot_wt = it.get("total_weight") if it.get("total_weight", 0) > 0 else (qty * unit_wt)

            outward_records.append({
                "outward_id": so_id,
                "voucher_no": so_no,
                "date": so_date,
                "ledger_id": lid,
                "party_name": party,
                "product_id": p_id,
                "product_name": p_info["name"],
                "quantity": qty,
                "weight": tot_wt,
                "unit_weight": unit_wt,
                "inward_id": it.get("inward_id") or so_inw_id,
                "inward_ids": so_inw_ids,
                "ref_no": it.get("ref_no") or so_ref,
            })

    # Allocation of outward items to inward items
    unlinked_outwards = []
    for out in outward_records:
        p_id = out["product_id"]
        matched_inv = None

        # Pass 1: exact item inward_id
        target_iid = out.get("inward_id")
        if target_iid:
            for inv in inward_records:
                if inv["inward_id"] == int(target_iid) and inv["product_id"] == p_id:
                    matched_inv = inv
                    break

        # Pass 2: voucher inward_ids list
        if not matched_inv and out.get("inward_ids"):
            for iid in out["inward_ids"]:
                for inv in inward_records:
                    if inv["inward_id"] == int(iid) and inv["product_id"] == p_id:
                        matched_inv = inv
                        break
                if matched_inv:
                    break

        # Pass 3: reference number match
        if not matched_inv and out.get("ref_no") and out["ref_no"] != "-":
            clean_out_ref = out["ref_no"].strip().lower()
            for inv in inward_records:
                clean_inv_ref = inv["ref_no"].strip().lower()
                if clean_inv_ref == clean_out_ref and inv["product_id"] == p_id:
                    matched_inv = inv
                    break

        # Pass 4: FIFO match on unallocated inward of same product
        if not matched_inv:
            for inv in inward_records:
                if inv["product_id"] == p_id and inv["unallocated_qty"] > 0:
                    matched_inv = inv
                    break

        # If matched:
        if matched_inv:
            matched_inv["outward_transactions"].append({
                "voucher_no": out["voucher_no"],
                "date": out["date"],
                "quantity": out["quantity"],
                "weight": out["weight"],
            })
            matched_inv["unallocated_qty"] -= out["quantity"]
        else:
            unlinked_outwards.append(out)

    # Group inward records by inward reference / document
    groups_map = {}
    for inv in inward_records:
        gkey = f"{inv['ref_no']}||{inv['voucher_no']}||{inv['date']}||{inv['party_name']}"
        if gkey not in groups_map:
            groups_map[gkey] = {
                "ref_no": inv["ref_no"],
                "voucher_no": inv["voucher_no"],
                "date": inv["date"],
                "party_name": inv["party_name"],
                "products": [],
                "subtotal": {
                    "inward_qty": 0.0,
                    "inward_weight": 0.0,
                    "outward_qty": 0.0,
                    "outward_weight": 0.0
                }
            }

        grp = groups_map[gkey]
        grp["products"].append({
            "product_id": inv["product_id"],
            "product_name": inv["product_name"],
            "inward_qty": inv["inward_qty"],
            "inward_weight": inv["inward_weight"],
            "outward_transactions": inv["outward_transactions"],
        })

        grp["subtotal"]["inward_qty"] += inv["inward_qty"]
        grp["subtotal"]["inward_weight"] += inv["inward_weight"]
        for otx in inv["outward_transactions"]:
            grp["subtotal"]["outward_qty"] += otx["quantity"]
            grp["subtotal"]["outward_weight"] += otx["weight"]

    # If there are any unlinked outward records, add them to a distinct group
    if unlinked_outwards:
        unlinked_group = {
            "ref_no": "Direct Outward",
            "voucher_no": "-",
            "date": unlinked_outwards[0]["date"],
            "party_name": unlinked_outwards[0]["party_name"],
            "products": [],
            "subtotal": {
                "inward_qty": 0.0,
                "inward_weight": 0.0,
                "outward_qty": 0.0,
                "outward_weight": 0.0
            }
        }
        for uo in unlinked_outwards:
            unlinked_group["products"].append({
                "product_id": uo["product_id"],
                "product_name": uo["product_name"],
                "inward_qty": 0.0,
                "inward_weight": 0.0,
                "outward_transactions": [{
                    "voucher_no": uo["voucher_no"],
                    "date": uo["date"],
                    "quantity": uo["quantity"],
                    "weight": uo["weight"]
                }]
            })
            unlinked_group["subtotal"]["outward_qty"] += uo["quantity"]
            unlinked_group["subtotal"]["outward_weight"] += uo["weight"]

        groups_map["__unlinked__"] = unlinked_group

    grouped_details = list(groups_map.values())

    grand_in_qty = sum(g["subtotal"]["inward_qty"] for g in grouped_details)
    grand_in_wt = sum(g["subtotal"]["inward_weight"] for g in grouped_details)
    grand_out_qty = sum(g["subtotal"]["outward_qty"] for g in grouped_details)
    grand_out_wt = sum(g["subtotal"]["outward_weight"] for g in grouped_details)

    grand_totals = {
        "total_inward_qty": grand_in_qty,
        "total_inward_weight": grand_in_wt,
        "total_outward_qty": grand_out_qty,
        "total_outward_weight": grand_out_wt,
        "balance_qty": grand_in_qty - grand_out_qty,
        "balance_weight": grand_in_wt - grand_out_wt
    }

    return {
        "movements": movements,
        "summary": {
            "total_inward_qty": total_in_qty,
            "total_inward_weight": total_in_wt,
            "total_outward_qty": total_out_qty,
            "total_outward_weight": total_out_wt,
            "closing_qty": max(0.0, running_qty),
            "closing_weight": max(0.0, running_weight),
        },
        "grouped_details": grouped_details,
        "grand_totals": grand_totals
    }


# ─────── Receivables / Payables ───────

@router.get("/ledger-receivables")
async def ledger_receivables(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    as_of_date: str = Query(default=None)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT l.id, l.name AS ledger, lg.name AS grp, "
            f"COALESCE(SUM(vl.dr_amount), 0) - COALESCE(SUM(vl.cr_amount), 0) AS balance "
            f"FROM master.ledgers l "
            f"JOIN master.ledger_groups lg ON lg.id = l.group_id AND lg.group_type = 'Assets' "
            f"LEFT JOIN {schema}.voucher_lines vl ON vl.ledger_id = l.id "
            f"LEFT JOIN {schema}.vouchers v ON v.id = vl.voucher_id AND v.voucher_date <= :aod "
            f"GROUP BY l.id, l.name, lg.name "
            f"HAVING COALESCE(SUM(vl.dr_amount), 0) - COALESCE(SUM(vl.cr_amount), 0) > 0 "
            f"ORDER BY l.name"
        ),
        {"aod": as_of_date}
    )
    return [dict(r) for r in result.mappings().all()]


@router.get("/payables")
async def payables(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    as_of_date: str = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT l.id, l.name AS ledger, lg.name AS grp, "
            f"COALESCE(SUM(vl.cr_amount), 0) - COALESCE(SUM(vl.dr_amount), 0) AS balance "
            f"FROM master.ledgers l "
            f"JOIN master.ledger_groups lg ON lg.id = l.group_id AND lg.group_type = 'Liability' "
            f"LEFT JOIN {schema}.voucher_lines vl ON vl.ledger_id = l.id "
            f"LEFT JOIN {schema}.vouchers v ON v.id = vl.voucher_id AND v.voucher_date <= :aod "
            f"GROUP BY l.id, l.name, lg.name "
            f"HAVING COALESCE(SUM(vl.cr_amount), 0) - COALESCE(SUM(vl.dr_amount), 0) > 0 "
            f"ORDER BY l.name"
        ),
        {"aod": as_of_date}
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Monthly Report ───────

@router.get("/monthly-report")
async def monthly_report(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    month: int = Query(...), year: int = Query(...)
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT voucher_type, SUM(amount) AS total "
            f"FROM {schema}.vouchers "
            f"WHERE EXTRACT(MONTH FROM voucher_date) = :m AND EXTRACT(YEAR FROM voucher_date) = :y "
            f"GROUP BY voucher_type"
        ),
        {"m": month, "y": year}
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Pending Bills ───────

@router.get("/pending-bills")
async def pending_bills(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027")
):
    schema = s(fy)
    result = await db.execute(
        text(
            f"SELECT jwb.id, jwb.bill_date::text, jwb.bill_no, COALESCE(jwb.customer_name, l.name) AS ledger, "
            f"jwb.total_amount, jwb.narration "
            f"FROM {schema}.job_work_bills jwb "
            f"LEFT JOIN master.ledgers l ON l.id = jwb.ledger_id "
            f"WHERE jwb.is_paid = FALSE ORDER BY jwb.bill_date"
        )
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Receivables (Job Work Bills) ───────

async def _ensure_payment_schema(db: DBSession, schema: str):
    try:
        await db.execute(text(f"""
            ALTER TABLE {schema}.job_work_bills 
            ADD COLUMN IF NOT EXISTS paid_amount NUMERIC(15,2) DEFAULT 0,
            ADD COLUMN IF NOT EXISTS pending_amount NUMERIC(15,2),
            ADD COLUMN IF NOT EXISTS taxable_paid BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS gst_paid BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS payment_status VARCHAR(20) DEFAULT 'UNPAID';
        """))

        await db.execute(text(f"""
            CREATE TABLE IF NOT EXISTS {schema}.job_work_bill_payments (
                id SERIAL PRIMARY KEY,
                bill_id INTEGER NOT NULL REFERENCES {schema}.job_work_bills(id) ON DELETE CASCADE,
                payment_date DATE NOT NULL,
                payment_mode VARCHAR(50) DEFAULT 'Bank Transfer',
                component VARCHAR(20) DEFAULT 'PARTIAL',
                taxable_amount NUMERIC(15,2) DEFAULT 0,
                gst_amount NUMERIC(15,2) DEFAULT 0,
                tds_amount NUMERIC(15,2) DEFAULT 0,
                net_paid_amount NUMERIC(15,2) DEFAULT 0,
                notes TEXT,
                created_at TIMESTAMP DEFAULT NOW()
            );
        """))
    except Exception as e:
        print("Error setting up job work payment schema:", e)


@router.get("/receivables")
async def receivables(
    current_user: CurrentUser,
    db: DBSession,
    fy: str = Query(default="2026_2027"),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    ledger_id: Optional[int] = Query(None),
    status: Optional[str] = Query(default="pending"),
):
    """
    Returns Job Work bills with aging buckets, date filters, status (pending/received/all) and per-ledger subtotals.
    """
    schema = s(fy)
    await _ensure_payment_schema(db, schema)
    fd = _norm_date(from_date)
    td = _norm_date(to_date)

    conds = ["1=1"]
    params: dict = {}

    if fd:
        conds.append("jwb.bill_date >= CAST(:fd AS date)")
        params["fd"] = fd
    if td:
        conds.append("jwb.bill_date <= CAST(:td AS date)")
        params["td"] = td
    if ledger_id:
        conds.append("jwb.ledger_id = :lid")
        params["lid"] = ledger_id

    if status == "pending":
        conds.append("jwb.is_paid = FALSE")
    elif status == "received":
        conds.append("jwb.is_paid = TRUE")

    where_str = "WHERE " + " AND ".join(conds)

    result = await db.execute(
        text(
            f"SELECT "
            f"  jwb.id, "
            f"  jwb.bill_no, "
            f"  jwb.bill_date::text, "
            f"  jwb.ledger_id, "
            f"  COALESCE(jwb.customer_name, l.name) AS ledger_name, "
            f"  COALESCE(jwb.amount, jwb.total_amount) AS taxable_amount, "
            f"  COALESCE(jwb.gst_amount, 0) AS gst_amount, "
            f"  COALESCE(jwb.cgst_amount, 0) AS cgst_amount, "
            f"  COALESCE(jwb.sgst_amount, 0) AS sgst_amount, "
            f"  ROUND(COALESCE(jwb.amount, jwb.total_amount, 0) * 0.01, 2) AS tds_amount, "
            f"  jwb.total_amount, "
            f"  jwb.net_amount, "
            f"  COALESCE(jwb.paid_amount, 0) AS paid_amount, "
            f"  COALESCE(jwb.pending_amount, jwb.total_amount) AS pending_amount, "
            f"  COALESCE(jwb.taxable_paid, FALSE) AS taxable_paid, "
            f"  COALESCE(jwb.gst_paid, FALSE) AS gst_paid, "
            f"  COALESCE(jwb.payment_status, CASE WHEN jwb.is_paid THEN 'PAID' ELSE 'UNPAID' END) AS payment_status, "
            f"  jwb.narration, "
            f"  jwb.dispatch_through, "
            f"  jwb.is_paid, "
            f"  jwb.payment_date::text, "
            f"  (CURRENT_DATE - jwb.bill_date::date) AS days_outstanding "
            f"FROM {schema}.job_work_bills jwb "
            f"LEFT JOIN master.ledgers l ON l.id = jwb.ledger_id "
            f"{where_str} "
            f"ORDER BY COALESCE(jwb.customer_name, l.name) ASC, jwb.bill_date ASC"
        ),
        params,
    )
    rows = [dict(r) for r in result.mappings().all()]

    # Compute aging bucket for each row
    for row in rows:
        days = int(row.get("days_outstanding") or 0)
        if days <= 30:
            row["aging_bucket"] = "0-30 days"
        elif days <= 60:
            row["aging_bucket"] = "31-60 days"
        elif days <= 90:
            row["aging_bucket"] = "61-90 days"
        else:
            row["aging_bucket"] = "90+ days"
        row["days_outstanding"] = days

    return rows




# ─────── Purchase Payables ───────

@router.get("/payables")
async def purchase_payables(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    from_date: str = Query(None), to_date: str = Query(None),
    ledger_id: int = Query(None),
):
    """Returns all Inward (Purchase) movements grouped to show outstanding payables per supplier."""
    schema = s(fy)
    conds = ["m.movement_type = 'Inward'"]
    params: dict = {}
    if from_date:
        conds.append("m.movement_date >= :fd")
        params["fd"] = from_date
    if to_date:
        conds.append("m.movement_date <= :td")
        params["td"] = to_date
    if ledger_id:
        conds.append("m.ledger_id = :lid")
        params["lid"] = ledger_id
    where = " AND ".join(conds)
    result = await db.execute(
        text(
            f"SELECT m.id, m.movement_no, m.movement_date::text, m.movement_type, "
            f"m.amount, m.ref_no, m.narration, "
            f"l.name AS supplier, "
            f"si.name AS stock_item_name, "
            f"m.quantity, m.rate, "
            f"u.symbol AS uom "
            f"FROM {schema}.stock_item_movements m "
            f"LEFT JOIN master.ledgers l ON l.id = m.ledger_id "
            f"LEFT JOIN master.stock_items si ON si.id = m.stock_item_id "
            f"LEFT JOIN master.units_of_measure u ON u.id = m.uom_id "
            f"WHERE {where} "
            f"ORDER BY m.movement_date DESC, m.id DESC"
        ),
        params,
    )
    return [dict(r) for r in result.mappings().all()]



@router.get("/staff-salary-account")
async def staff_salary_account(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    ledger_id: Optional[int] = Query(None), month: Optional[int] = Query(None), year: Optional[int] = Query(None)
):
    schema = s(fy)
    conds = ["(l.ledger_type = 'Staff' OR lg.name LIKE '%Staff%' OR lg.name LIKE '%Salary%')"]
    params: dict = {}
    if ledger_id:
        conds.append("sv.ledger_id = :lid")
        params["lid"] = ledger_id
    if month:
        conds.append("sv.month = :m")
        params["m"] = month
    if year:
        conds.append("sv.year = :y")
        params["y"] = year
    result = await db.execute(
        text(
            f"SELECT sv.*, l.name AS ledger_name "
            f"FROM {schema}.salary_vouchers sv "
            f"JOIN master.ledgers l ON l.id = sv.ledger_id "
            f"LEFT JOIN master.ledger_groups lg ON lg.id = l.group_id "
            f"WHERE {' AND '.join(conds)} ORDER BY sv.voucher_date DESC"
        ),
        params
    )
    return [dict(r) for r in result.mappings().all()]


# ─────── Stock Summary ───────

@router.get("/stock-summary")
async def stock_summary(
    current_user: CurrentUser, db: DBSession, fy: str = Query(default="2026_2027"),
    from_date: str = Query(None), to_date: str = Query(None)
):
    schema = s(fy)
    conds_in = []
    conds_out = []
    params = {}
    
    if from_date:
        conds_in.append("si.inward_date >= :fd")
        conds_out.append("so.outward_date >= :fd")
        params["fd"] = from_date
    if to_date:
        conds_in.append("si.inward_date <= :td")
        conds_out.append("so.outward_date <= :td")
        params["td"] = to_date
        
    where_in_and = f"AND {' AND '.join(conds_in)}" if conds_in else ""
    where_out_and = f"AND {' AND '.join(conds_out)}" if conds_out else ""
    
    query = f"""
    WITH in_unrolled AS (
      SELECT 
        si.id,
        si.inward_date::text AS tx_date,
        si.inward_no AS voucher_no,
        COALESCE(NULLIF(si.ref_no, ''), NULLIF(si.serial_no, ''), '-') AS ref_no,
        si.ledger_id,
        si.quantity AS qty,
        COALESCE(NULLIF(si.total_weight, 0), si.weight, 0) AS wt
      FROM {schema}.stock_inward si
      WHERE jsonb_array_length(COALESCE(si.items, '[]'::jsonb)) = 0 {where_in_and}
      UNION ALL
      SELECT 
        si.id,
        si.inward_date::text AS tx_date,
        si.inward_no AS voucher_no,
        COALESCE(NULLIF(si.ref_no, ''), NULLIF(si.serial_no, ''), '-') AS ref_no,
        si.ledger_id,
        COALESCE((item->>'quantity')::numeric, 0) AS qty,
        COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS wt
      FROM {schema}.stock_inward si,
        jsonb_array_elements(COALESCE(si.items, '[]'::jsonb)) AS item
      WHERE jsonb_array_length(COALESCE(si.items, '[]'::jsonb)) > 0 {where_in_and}
    ),
    in_grouped AS (
      SELECT 
        id, tx_date, voucher_no, ref_no, ledger_id,
        SUM(qty) AS inward_qty,
        SUM(wt) AS inward_weight,
        0::numeric AS outward_qty,
        0::numeric AS outward_weight
      FROM in_unrolled
      GROUP BY id, tx_date, voucher_no, ref_no, ledger_id
    ),
    out_unrolled AS (
      SELECT 
        so.id,
        so.outward_date::text AS tx_date,
        so.outward_no AS voucher_no,
        COALESCE(NULLIF(so.ref_no, ''), NULLIF(so.serial_no, ''), '-') AS ref_no,
        so.ledger_id,
        so.quantity AS qty,
        COALESCE(NULLIF(so.total_weight, 0), so.weight, 0) AS wt
      FROM {schema}.stock_outward so
      WHERE jsonb_array_length(COALESCE(so.items, '[]'::jsonb)) = 0 {where_out_and}
      UNION ALL
      SELECT 
        so.id,
        so.outward_date::text AS tx_date,
        so.outward_no AS voucher_no,
        COALESCE(NULLIF(so.ref_no, ''), NULLIF(so.serial_no, ''), '-') AS ref_no,
        so.ledger_id,
        COALESCE((item->>'quantity')::numeric, 0) AS qty,
        COALESCE((item->>'total_weight')::numeric, (item->>'weight')::numeric, 0) AS wt
      FROM {schema}.stock_outward so,
        jsonb_array_elements(COALESCE(so.items, '[]'::jsonb)) AS item
      WHERE jsonb_array_length(COALESCE(so.items, '[]'::jsonb)) > 0 {where_out_and}
    ),
    out_grouped AS (
      SELECT 
        id, tx_date, voucher_no, ref_no, ledger_id,
        0::numeric AS inward_qty,
        0::numeric AS inward_weight,
        SUM(qty) AS outward_qty,
        SUM(wt) AS outward_weight
      FROM out_unrolled
      GROUP BY id, tx_date, voucher_no, ref_no, ledger_id
    )
    SELECT 
      g.tx_date, g.voucher_no, g.ref_no,
      COALESCE(l.name, '-') AS particulars,
      g.inward_qty, g.inward_weight,
      g.outward_qty, g.outward_weight
    FROM (
      SELECT * FROM in_grouped
      UNION ALL
      SELECT * FROM out_grouped
    ) g
    LEFT JOIN master.ledgers l ON l.id = g.ledger_id
    ORDER BY g.tx_date ASC, g.voucher_no ASC
    """
    
    result = await db.execute(text(query), params)
    return [dict(r) for r in result.mappings().all()]

