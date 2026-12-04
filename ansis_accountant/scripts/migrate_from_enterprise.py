#!/usr/bin/env python3
"""
Idempotent Odoo 18 Enterprise Accounting -> ANSIS Accounting Suite (LGPL-3) cutover script.

Safely detaches and remaps Enterprise module ownership to the 1:1 mirrored ANSIS modules:
  - accountant -> ansis_accountant
  - account_accountant -> ansis_account_accountant
  - account_reports -> ansis_account_reports
  - account_followup -> ansis_account_followup
  - account_bank_statement_import -> ansis_account_bank_statement_import
  - account_bank_statement_import_csv -> ansis_account_bank_statement_import_csv
  - l10n_sg_reports -> ansis_l10n_sg_reports

Preserves all business tables, custom/referenced reports, fiscal years, follow-up levels,
bank statement deduplication hashes, user accounting groups, and inline deferral dates
without cascade deletion.

Usage:
    python3 migrate_from_enterprise.py --dsn "dbname=mydb user=odoo" --dry-run
    python3 migrate_from_enterprise.py --host db.example.com --port 1488 --dbname seq8 --user odoo --execute
"""

import argparse
import json
import sys

try:
    import psycopg2
except ImportError:
    psycopg2 = None

ENTERPRISE_TO_ANSIS = {
    "accountant": "ansis_accountant",
    "account_accountant": "ansis_account_accountant",
    "account_reports": "ansis_account_reports",
    "account_bank_statement_import": "ansis_account_bank_statement_import",
    "account_bank_statement_import_csv": "ansis_account_bank_statement_import_csv",
    "account_followup": "ansis_account_followup",
    "l10n_sg_reports": "ansis_l10n_sg_reports",
}
ENTERPRISE_MODULES = tuple(ENTERPRISE_TO_ANSIS.keys())
ENTERPRISE_LIST = list(ENTERPRISE_MODULES)

USER_DATA_MODELS = (
    "account.fiscal.year",
    "account.reconcile.model",
    "account_followup.followup.line",
)

CLEANUP_XMLID_MODELS = (
    "ir.ui.view",
    "ir.asset",
    "ir.actions.client",
    "ir.actions.act_window",
    "ir.actions.server",
    "ir.ui.menu",
    "ir.model.access",
    "ir.rule",
    "ir.cron",
    "digest.tip",
    "web_tour.tour",
)

REPORT_XMLID_TABLE_MAP = (
    ("account.report", "account_report"),
    ("account.report.line", "account_report_line"),
    ("account.report.column", "account_report_column"),
    ("account.report.expression", "account_report_expression"),
)

PRESERVED_CHECKS = (
    ("account_fiscal_year", "SELECT count(*) FROM account_fiscal_year"),
    ("account_report", "SELECT count(*) FROM account_report"),
    ("account_report_line", "SELECT count(*) FROM account_report_line"),
    ("account_reconcile_model", "SELECT count(*) FROM account_reconcile_model"),
    ("account_followup_followup_line", "SELECT count(*) FROM account_followup_followup_line"),
    (
        "bank_statement_lines_with_import_id",
        "SELECT count(*) FROM account_bank_statement_line WHERE unique_import_id IS NOT NULL",
    ),
    (
        "deferred_move_lines",
        "SELECT count(*) FROM account_move_line WHERE deferred_start_date IS NOT NULL OR deferred_end_date IS NOT NULL",
    ),
)


def _table_exists(cur, table_name):
    cur.execute(
        "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = %s)",
        (table_name,),
    )
    return cur.fetchone()[0]


def _column_exists(cur, table_name, col_name):
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s AND column_name = %s
        )
        """,
        (table_name, col_name),
    )
    return cur.fetchone()[0]


def _get_xmlid_res_id(cur, module, name, model):
    cur.execute(
        """
        SELECT res_id FROM ir_model_data
        WHERE module = %s AND name = %s AND model = %s AND res_id IS NOT NULL
        LIMIT 1
        """,
        (module, name, model),
    )
    row = cur.fetchone()
    return row[0] if row else None


def _collect_preserved_counts(cur):
    counts = {}
    for label, sql in PRESERVED_CHECKS:
        if label == "bank_statement_lines_with_import_id":
            ok = _table_exists(cur, "account_bank_statement_line") and _column_exists(
                cur, "account_bank_statement_line", "unique_import_id"
            )
        elif label == "deferred_move_lines":
            ok = _table_exists(cur, "account_move_line") and _column_exists(
                cur, "account_move_line", "deferred_start_date"
            )
        else:
            ok = _table_exists(cur, label)
        if not ok:
            counts[label] = 0
            continue
        cur.execute(sql)
        counts[label] = int(cur.fetchone()[0])
    return counts


def _collect_blocking_dependents(cur):
    cur.execute(
        """
        SELECT DISTINCT m.name, m.state, d.name AS depends_on
        FROM ir_module_module_dependency d
        JOIN ir_module_module m ON m.id = d.module_id
        WHERE d.name = ANY(%s)
          AND m.name <> ALL(%s)
          AND m.state IN ('installed', 'to install', 'to upgrade')
        ORDER BY m.name, d.name
        """,
        (ENTERPRISE_LIST, ENTERPRISE_LIST),
    )
    return [{"module": mod, "state": state, "depends_on": dep} for mod, state, dep in cur.fetchall()]


def _audit_menus(cur, menu_accounting_id):
    menus_to_reparent = 0
    menu_parent_paths_to_update = 0
    if menu_accounting_id is not None:
        cur.execute("SELECT count(*) FROM ir_ui_menu WHERE parent_id = %s", (menu_accounting_id,))
        menus_to_reparent = int(cur.fetchone()[0])
        cur.execute("SELECT count(*) FROM ir_ui_menu WHERE parent_path LIKE %s", (f"{menu_accounting_id}/%",))
        menu_parent_paths_to_update = int(cur.fetchone()[0])

    cur.execute(
        """
        SELECT m.id, COALESCE(m.name->>'en_US', m.name::text), m.parent_id, d_child.module
        FROM ir_ui_menu m
        LEFT JOIN ir_model_data d_child ON d_child.model = 'ir.ui.menu' AND d_child.res_id = m.id
        WHERE m.parent_id IN (
            SELECT res_id FROM ir_model_data
            WHERE model = 'ir.ui.menu' AND module = ANY(%s) AND res_id IS NOT NULL
        )
          AND (%s IS NULL OR m.parent_id <> %s)
          AND (d_child.module IS NULL OR d_child.module <> ALL(%s))
        ORDER BY m.id
        """,
        (ENTERPRISE_LIST, menu_accounting_id, menu_accounting_id, ENTERPRISE_LIST),
    )
    non_enterprise_children = [
        {"id": row[0], "name": row[1], "parent_id": row[2], "module": row[3]} for row in cur.fetchall()
    ]

    cur.execute(
        """
        SELECT count(*) FROM ir_ui_menu
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = ANY(%s) AND model = 'ir.ui.menu' AND res_id IS NOT NULL
        )
        """,
        (ENTERPRISE_LIST,),
    )
    enterprise_menus = int(cur.fetchone()[0])

    return {
        "menus_to_reparent": menus_to_reparent,
        "menu_parent_paths_to_update": menu_parent_paths_to_update,
        "non_enterprise_child_menus": non_enterprise_children,
        "enterprise_menus": enterprise_menus,
    }


def _audit_reports(cur):
    if not _table_exists(cur, "account_report"):
        return [], [], [], 0

    cur.execute(
        """
        SELECT r.id
        FROM account_report r
        JOIN ir_model_data d ON d.model = 'account.report' AND d.res_id = r.id
        WHERE d.module = 'account_reports'
        ORDER BY r.id
        """
    )
    stock_ids = [row[0] for row in cur.fetchall()]

    protected_set = set()
    if stock_ids:
        if _table_exists(cur, "account_move") and _column_exists(cur, "account_move", "tax_closing_report_id"):
            cur.execute(
                """
                SELECT DISTINCT tax_closing_report_id
                FROM account_move
                WHERE tax_closing_report_id = ANY(%s)
                """,
                (stock_ids,),
            )
            protected_set.update(row[0] for row in cur.fetchall())

        if _table_exists(cur, "account_report_annotation") and _column_exists(
            cur, "account_report_annotation", "report_id"
        ):
            cur.execute(
                """
                SELECT DISTINCT report_id
                FROM account_report_annotation
                WHERE report_id = ANY(%s)
                """,
                (stock_ids,),
            )
            protected_set.update(row[0] for row in cur.fetchall())

        if _column_exists(cur, "account_report", "root_report_id"):
            cur.execute(
                """
                SELECT DISTINCT root_report_id
                FROM account_report
                WHERE root_report_id = ANY(%s) AND id <> ALL(%s)
                """,
                (stock_ids, stock_ids),
            )
            protected_set.update(row[0] for row in cur.fetchall())

        if (
            _table_exists(cur, "account_report_external_value")
            and _column_exists(cur, "account_report_external_value", "target_report_expression_id")
            and _table_exists(cur, "account_report_expression")
            and _table_exists(cur, "account_report_line")
        ):
            cur.execute(
                """
                SELECT DISTINCT l.report_id
                FROM account_report_external_value ev
                JOIN account_report_expression e ON e.id = ev.target_report_expression_id
                JOIN account_report_line l ON l.id = e.report_line_id
                WHERE l.report_id = ANY(%s)
                """,
                (stock_ids,),
            )
            protected_set.update(row[0] for row in cur.fetchall())

    protected_ids = sorted(protected_set)
    removable_ids = [rid for rid in stock_ids if rid not in protected_set]

    stale_handler_count = 0
    if _column_exists(cur, "account_report", "custom_handler_model_id"):
        cur.execute(
            """
            SELECT count(*)
            FROM account_report
            WHERE custom_handler_model_id IN (
                SELECT res_id FROM ir_model_data
                WHERE module = ANY(%s) AND model = 'ir.model' AND res_id IS NOT NULL
            )
            """,
            (ENTERPRISE_LIST,),
        )
        stale_handler_count = int(cur.fetchone()[0])

    return stock_ids, protected_ids, removable_ids, stale_handler_count


def _execute_cutover(cur, menu_finance_id, menu_accounting_id, protected_ids, removable_ids, summary):
    actions = summary["actions"]

    # 1. Reparent core account menus back to account.menu_finance & rebuild parent_path
    menus_reparented = 0
    parent_paths_updated = 0
    if menu_accounting_id is not None and menu_finance_id is not None:
        cur.execute(
            "UPDATE ir_ui_menu SET parent_id = %s WHERE parent_id = %s",
            (menu_finance_id, menu_accounting_id),
        )
        menus_reparented = cur.rowcount
        cur.execute(
            "UPDATE ir_ui_menu SET parent_path = regexp_replace(parent_path, %s, %s) WHERE parent_path LIKE %s",
            (f"^{menu_accounting_id}/", f"{menu_finance_id}/", f"{menu_accounting_id}/%"),
        )
        parent_paths_updated = cur.rowcount
    actions["menus_reparented"] = menus_reparented
    actions["menu_parent_paths_updated"] = parent_paths_updated

    # 2. Deactivate Enterprise crons
    cur.execute(
        """
        UPDATE ir_cron
        SET active = FALSE
        WHERE active = TRUE
          AND id IN (
              SELECT res_id FROM ir_model_data
              WHERE module = ANY(%s) AND model = 'ir.cron' AND res_id IS NOT NULL
          )
        """,
        (ENTERPRISE_LIST,),
    )
    actions["deactivated_enterprise_crons"] = cur.rowcount

    # 3. Deactivate Enterprise views & delete Enterprise assets
    cur.execute(
        """
        UPDATE ir_ui_view
        SET active = FALSE
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = ANY(%s) AND model = 'ir.ui.view' AND res_id IS NOT NULL
        )
        """,
        (ENTERPRISE_LIST,),
    )
    actions["deactivated_enterprise_views"] = cur.rowcount

    cur.execute(
        """
        DELETE FROM ir_asset
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = ANY(%s) AND model = 'ir.asset' AND res_id IS NOT NULL
        )
        """,
        (ENTERPRISE_LIST,),
    )
    actions["removed_enterprise_assets"] = cur.rowcount

    # 4. Delete Enterprise menus, ir_model_access, and ir_rule rows (keep res_groups intact)
    for model_name, table_name, action_key in (
        ("ir.ui.menu", "ir_ui_menu", "removed_enterprise_menus"),
        ("ir.model.access", "ir_model_access", "removed_enterprise_acls"),
        ("ir.rule", "ir_rule", "removed_enterprise_rules"),
    ):
        cur.execute(
            f"""
            DELETE FROM {table_name}
            WHERE id IN (
                SELECT res_id FROM ir_model_data
                WHERE module = ANY(%s) AND model = %s AND res_id IS NOT NULL
            )
            """,
            (ENTERPRISE_LIST, model_name),
        )
        actions[action_key] = cur.rowcount

    # 5. Reset stale Enterprise custom handlers on core account & remaining reports
    reset_handlers = 0
    if _table_exists(cur, "account_report") and _column_exists(cur, "account_report", "custom_handler_model_id"):
        cur.execute(
            """
            UPDATE account_report
            SET custom_handler_model_id = NULL
            WHERE custom_handler_model_id IN (
                SELECT res_id FROM ir_model_data
                WHERE module = ANY(%s) AND model = 'ir.model' AND res_id IS NOT NULL
            )
            """,
            (ENTERPRISE_LIST,),
        )
        reset_handlers = cur.rowcount
    actions["reset_report_handlers"] = reset_handlers

    # 6. Delete unreferenced stock Enterprise account.report rows; protect referenced ones
    removed_reports = 0
    if removable_ids:
        if _table_exists(cur, "account_report_section_rel"):
            cur.execute(
                """
                DELETE FROM account_report_section_rel
                WHERE main_report_id = ANY(%s) OR sub_report_id = ANY(%s)
                """,
                (removable_ids, removable_ids),
            )
        cur.execute("DELETE FROM account_report WHERE id = ANY(%s)", (removable_ids,))
        removed_reports = cur.rowcount
    actions["removed_stock_enterprise_reports"] = removed_reports

    protected_noupdate = 0
    if protected_ids:
        cur.execute(
            """
            UPDATE ir_model_data
            SET noupdate = TRUE
            WHERE module = 'account_reports'
              AND model = 'account.report'
              AND res_id = ANY(%s)
              AND noupdate = FALSE
            """,
            (protected_ids,),
        )
        protected_noupdate = cur.rowcount
    actions["protected_enterprise_reports_noupdate"] = protected_noupdate

    # 7. Protect & remap genuine 1:1 user-data XMLIDs (fiscal years, reconcile models, follow-up lines)
    cur.execute(
        """
        UPDATE ir_model_data
        SET noupdate = TRUE
        WHERE module = ANY(%s)
          AND model = ANY(%s)
          AND noupdate = FALSE
        """,
        (ENTERPRISE_LIST, list(USER_DATA_MODELS)),
    )

    remap_pairs = (
        ("account_followup", "ansis_account_followup", "account_followup.followup.line"),
        ("account_accountant", "ansis_account_accountant", "account.fiscal.year"),
    )
    remapped_total = 0
    for old_mod, new_mod, model_name in remap_pairs:
        cur.execute(
            """
            UPDATE ir_model_data AS old_imd
            SET module = %s
            WHERE old_imd.module = %s
              AND old_imd.model = %s
              AND NOT EXISTS (
                  SELECT 1 FROM ir_model_data AS clash
                  WHERE clash.module = %s AND clash.name = old_imd.name
              )
            """,
            (new_mod, old_mod, model_name, new_mod),
        )
        remapped_total += cur.rowcount
    actions["xmlids_remapped"] = remapped_total

    # 8. Clean Enterprise UI/action/cron/ACL XMLIDs + orphaned stock account_reports XMLIDs
    cur.execute(
        """
        DELETE FROM ir_model_data
        WHERE module = ANY(%s) AND model = ANY(%s)
        """,
        (ENTERPRISE_LIST, list(CLEANUP_XMLID_MODELS)),
    )
    removed_xmlids = cur.rowcount

    for model_name, table_name in REPORT_XMLID_TABLE_MAP:
        if not _table_exists(cur, table_name):
            continue
        cur.execute(
            f"""
            DELETE FROM ir_model_data
            WHERE module = 'account_reports'
              AND model = %s
              AND (res_id IS NULL OR NOT EXISTS (SELECT 1 FROM {table_name} t WHERE t.id = res_id))
            """,
            (model_name,),
        )
        removed_xmlids += cur.rowcount
    actions["removed_enterprise_xmlids"] = removed_xmlids

    # 9. Flip Enterprise modules to uninstalled; queue ANSIS modules only when cutover occurred
    cur.execute(
        """
        UPDATE ir_module_module
        SET state = 'uninstalled'
        WHERE name = ANY(%s) AND state IN ('installed', 'to upgrade', 'to remove')
        """,
        (ENTERPRISE_LIST,),
    )
    modules_uninstalled = cur.rowcount
    actions["modules_uninstalled"] = modules_uninstalled

    ansis_queued = 0
    if modules_uninstalled > 0:
        cur.execute("SELECT state FROM ir_module_module WHERE name = 'l10n_sg' LIMIT 1")
        l10n_sg_row = cur.fetchone()
        l10n_sg_installed = bool(l10n_sg_row and l10n_sg_row[0] == "installed")
        ansis_targets = [
            mod for mod in ENTERPRISE_TO_ANSIS.values() if mod != "ansis_l10n_sg_reports" or l10n_sg_installed
        ]
        cur.execute(
            """
            UPDATE ir_module_module
            SET state = CASE WHEN state = 'uninstalled' THEN 'to install' ELSE 'to upgrade' END
            WHERE name = ANY(%s)
            """,
            (ansis_targets,),
        )
        ansis_queued = cur.rowcount
    actions["ansis_modules_queued"] = ansis_queued


def _connect_db(dsn=None, conn_kwargs=None):
    if psycopg2 is None:
        raise RuntimeError("psycopg2 is required to run migrate_from_enterprise.py")
    kwargs = {k: v for k, v in (conn_kwargs or {}).items() if v is not None}
    if not dsn and not kwargs.get("dbname"):
        raise ValueError("Either --dsn or --dbname must be provided")
    if dsn:
        return psycopg2.connect(dsn, **kwargs)
    return psycopg2.connect(**kwargs)


def run_migration(dsn=None, execute=False, force=False, conn_kwargs=None):
    conn = _connect_db(dsn=dsn, conn_kwargs=conn_kwargs)
    conn.autocommit = False
    summary = {
        "mode": "execute" if execute else "dry-run",
        "module_mapping": ENTERPRISE_TO_ANSIS,
        "enterprise_modules_found": [],
        "blocking_dependents": [],
        "preserved_counts": {},
        "actions": {},
    }

    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, state FROM ir_module_module WHERE name = ANY(%s) ORDER BY name",
                (ENTERPRISE_LIST,),
            )
            summary["enterprise_modules_found"] = [{"name": name, "state": state} for name, state in cur.fetchall()]
            summary["blocking_dependents"] = _collect_blocking_dependents(cur)
            summary["preserved_counts"] = _collect_preserved_counts(cur)

            cur.execute(
                """
                SELECT count(*) FROM ir_model_data
                WHERE module = ANY(%s)
                  AND model = ANY(%s)
                  AND noupdate = FALSE
                """,
                (ENTERPRISE_LIST, list(USER_DATA_MODELS)),
            )
            noupdate_protected = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT count(*) FROM ir_model_data
                WHERE module = ANY(%s) AND model = ANY(%s)
                """,
                (ENTERPRISE_LIST, list(CLEANUP_XMLID_MODELS)),
            )
            enterprise_ui_xmlids = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT count(*) FROM ir_cron
                WHERE active = TRUE
                  AND id IN (
                      SELECT res_id FROM ir_model_data
                      WHERE module = ANY(%s) AND model = 'ir.cron' AND res_id IS NOT NULL
                  )
                """,
                (ENTERPRISE_LIST,),
            )
            active_crons = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT count(*) FROM ir_model_access
                WHERE id IN (
                    SELECT res_id FROM ir_model_data
                    WHERE module = ANY(%s) AND model = 'ir.model.access' AND res_id IS NOT NULL
                )
                """,
                (ENTERPRISE_LIST,),
            )
            enterprise_acls = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT count(*) FROM ir_rule
                WHERE id IN (
                    SELECT res_id FROM ir_model_data
                    WHERE module = ANY(%s) AND model = 'ir.rule' AND res_id IS NOT NULL
                )
                """,
                (ENTERPRISE_LIST,),
            )
            enterprise_rules = int(cur.fetchone()[0])

            menu_finance_id = _get_xmlid_res_id(cur, "account", "menu_finance", "ir.ui.menu")
            menu_accounting_id = _get_xmlid_res_id(cur, "accountant", "menu_accounting", "ir.ui.menu")
            menu_audit = _audit_menus(cur, menu_accounting_id)
            _stock_ids, protected_ids, removable_ids, stale_handler_count = _audit_reports(cur)

            summary["actions"] = {
                "noupdate_protected_rows": noupdate_protected,
                "enterprise_ui_xmlids": enterprise_ui_xmlids,
                **menu_audit,
                "active_enterprise_crons": active_crons,
                "enterprise_acls": enterprise_acls,
                "enterprise_rules": enterprise_rules,
                "removable_stock_enterprise_reports": len(removable_ids),
                "protected_enterprise_reports": len(protected_ids),
                "stale_report_handlers": stale_handler_count,
            }

            if execute:
                blockers = []
                if summary["blocking_dependents"]:
                    mods = ", ".join(b["module"] for b in summary["blocking_dependents"])
                    blockers.append(f"blocking Enterprise dependents installed: {mods}")
                if menu_audit["non_enterprise_child_menus"]:
                    menus = ", ".join(str(m["id"]) for m in menu_audit["non_enterprise_child_menus"])
                    blockers.append(f"non-Enterprise child menus under Enterprise parents: {menus}")
                if blockers and not force:
                    raise RuntimeError(
                        "Pre-flight safety check failed (" + "; ".join(blockers) + "). Re-run with --force to override."
                    )

                _execute_cutover(
                    cur,
                    menu_finance_id=menu_finance_id,
                    menu_accounting_id=menu_accounting_id,
                    protected_ids=protected_ids,
                    removable_ids=removable_ids,
                    summary=summary,
                )
                conn.commit()
            else:
                conn.rollback()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return summary


def main():
    parser = argparse.ArgumentParser(
        description="Cutover Odoo 18 Enterprise Accounting DB to ANSIS Accounting Suite (LGPL-3)"
    )
    parser.add_argument("--dsn", help="PostgreSQL DSN string")
    parser.add_argument("-H", "--host", help="PostgreSQL host")
    parser.add_argument("-p", "--port", type=int, help="PostgreSQL port")
    parser.add_argument("-d", "--dbname", help="PostgreSQL database name")
    parser.add_argument("-U", "--user", help="PostgreSQL user")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True, help="Inspect only (default)")
    group.add_argument("--execute", action="store_true", help="Apply database cutover changes")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Override pre-flight safety aborts (blocking dependents / non-Enterprise child menus)",
    )
    args = parser.parse_args()

    conn_kwargs = {
        "host": args.host,
        "port": args.port,
        "dbname": args.dbname,
        "user": args.user,
    }
    try:
        res = run_migration(
            dsn=args.dsn,
            execute=args.execute,
            force=args.force,
            conn_kwargs=conn_kwargs,
        )
    except (ValueError, RuntimeError) as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
