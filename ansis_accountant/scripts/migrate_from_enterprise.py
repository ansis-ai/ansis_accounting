#!/usr/bin/env python3
# -*- coding: utf-8 -*-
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

Preserves all business tables, custom reports, fiscal years, follow-up levels, bank
statement deduplication hashes, and inline deferral dates without cascade deletion.

Usage:
    python3 migrate_from_enterprise.py --dsn "dbname=mydb user=odoo" --dry-run
    python3 migrate_from_enterprise.py --dsn "dbname=mydb user=odoo" --execute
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

PRESERVED_CHECKS = [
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
]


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


def run_migration(dsn, execute=False):
    if psycopg2 is None:
        raise RuntimeError("psycopg2 is required to run migrate_from_enterprise.py")

    conn = psycopg2.connect(dsn)
    conn.autocommit = False
    summary = {
        "mode": "execute" if execute else "dry-run",
        "module_mapping": ENTERPRISE_TO_ANSIS,
        "enterprise_modules_found": [],
        "preserved_counts": {},
        "actions": {},
    }

    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, state FROM ir_module_module WHERE name = ANY(%s) ORDER BY name",
                (list(ENTERPRISE_MODULES),),
            )
            summary["enterprise_modules_found"] = [
                {"name": name, "state": state} for name, state in cur.fetchall()
            ]

            for label, sql in PRESERVED_CHECKS:
                if label == "bank_statement_lines_with_import_id":
                    if not (_table_exists(cur, "account_bank_statement_line") and _column_exists(cur, "account_bank_statement_line", "unique_import_id")):
                        summary["preserved_counts"][label] = 0
                        continue
                elif label == "deferred_move_lines":
                    if not (_table_exists(cur, "account_move_line") and _column_exists(cur, "account_move_line", "deferred_start_date")):
                        summary["preserved_counts"][label] = 0
                        continue
                elif not _table_exists(cur, label):
                    summary["preserved_counts"][label] = 0
                    continue
                cur.execute(sql)
                summary["preserved_counts"][label] = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT count(*) FROM ir_model_data
                WHERE module = ANY(%s)
                  AND model IN (
                      'account.fiscal.year',
                      'account.report',
                      'account.report.line',
                      'account.report.expression',
                      'account.report.column',
                      'account.report.external.value',
                      'account.reconcile.model',
                      'account_followup.followup.line'
                  )
                  AND noupdate = FALSE
                """,
                (list(ENTERPRISE_MODULES),),
            )
            summary["actions"]["noupdate_protected_rows"] = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT count(*) FROM ir_model_data
                WHERE module = ANY(%s)
                  AND model IN ('ir.ui.view', 'ir.asset', 'ir.actions.client', 'ir.ui.menu')
                """,
                (list(ENTERPRISE_MODULES),),
            )
            summary["actions"]["enterprise_ui_xmlids"] = int(cur.fetchone()[0])

            if execute:
                cur.execute(
                    """
                    UPDATE ir_model_data
                    SET noupdate = TRUE
                    WHERE module = ANY(%s)
                      AND model IN (
                          'account.fiscal.year',
                          'account.report',
                          'account.report.line',
                          'account.report.expression',
                          'account.report.column',
                          'account.report.external.value',
                          'account.reconcile.model',
                          'account_followup.followup.line'
                      )
                    """,
                    (list(ENTERPRISE_MODULES),),
                )

                remap_pairs = [
                    ("account_followup", "ansis_account_followup", "account_followup.followup.line"),
                    ("account_reports", "ansis_account_reports", "account.report"),
                    ("account_reports", "ansis_account_reports", "account.report.line"),
                    ("account_reports", "ansis_account_reports", "account.report.expression"),
                    ("account_reports", "ansis_account_reports", "account.report.column"),
                    ("account_accountant", "ansis_account_accountant", "account.fiscal.year"),
                ]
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
                summary["actions"]["xmlids_remapped"] = remapped_total

                cur.execute(
                    """
                    UPDATE ir_ui_view
                    SET active = FALSE
                    WHERE id IN (
                        SELECT res_id FROM ir_model_data
                        WHERE module = ANY(%s) AND model = 'ir.ui.view' AND res_id IS NOT NULL
                    )
                    """,
                    (list(ENTERPRISE_MODULES),),
                )
                summary["actions"]["deactivated_enterprise_views"] = cur.rowcount

                cur.execute(
                    """
                    DELETE FROM ir_asset
                    WHERE id IN (
                        SELECT res_id FROM ir_model_data
                        WHERE module = ANY(%s) AND model = 'ir.asset' AND res_id IS NOT NULL
                    )
                    """,
                    (list(ENTERPRISE_MODULES),),
                )
                summary["actions"]["removed_enterprise_assets"] = cur.rowcount

                cur.execute(
                    """
                    DELETE FROM ir_model_data
                    WHERE module = ANY(%s)
                      AND model IN ('ir.ui.view', 'ir.asset', 'ir.actions.client', 'ir.ui.menu', 'ir.model.access', 'ir.rule')
                    """,
                    (list(ENTERPRISE_MODULES),),
                )
                summary["actions"]["removed_enterprise_ui_xmlids"] = cur.rowcount

                cur.execute(
                    """
                    UPDATE ir_module_module
                    SET state = 'uninstalled'
                    WHERE name = ANY(%s) AND state IN ('installed', 'to upgrade', 'to remove')
                    """,
                    (list(ENTERPRISE_MODULES),),
                )
                summary["actions"]["modules_uninstalled"] = cur.rowcount

                cur.execute(
                    """
                    UPDATE ir_module_module
                    SET state = CASE WHEN state = 'uninstalled' THEN 'to install' ELSE 'to upgrade' END
                    WHERE name = ANY(%s)
                    """,
                    (list(ENTERPRISE_TO_ANSIS.values()),),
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
    parser.add_argument("--dsn", required=True, help="PostgreSQL DSN string")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True, help="Inspect only (default)")
    group.add_argument("--execute", action="store_true", help="Apply database cutover changes")
    args = parser.parse_args()

    res = run_migration(args.dsn, execute=args.execute)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
