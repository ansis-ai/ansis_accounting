# -*- coding: utf-8 -*-

_INSTALL_MENU_LABELS = {
    "zh_CN": "会计",
    "zh_SG": "会计",
    "zh_TW": "會計",
    "zh_HK": "會計",
}

_UNINSTALL_MENU_LABELS = {
    "zh_CN": "开票",
    "zh_SG": "开票",
    "zh_TW": "開票",
    "zh_HK": "開票",
}


def _menu_label_for_lang(lang_code, uninstall=False):
    if uninstall:
        if lang_code in _UNINSTALL_MENU_LABELS:
            return _UNINSTALL_MENU_LABELS[lang_code]
        return "Invoicing"
    if lang_code in _INSTALL_MENU_LABELS:
        return _INSTALL_MENU_LABELS[lang_code]
    return "Accounting"


def sync_accounting_menu_translations(env, uninstall=False):
    """Update account.menu_finance label across all active installed languages."""
    finance_menu = env.ref("account.menu_finance", raise_if_not_found=False)
    if not finance_menu:
        return

    active_langs = set(env["res.lang"].search([("active", "=", True)]).mapped("code"))
    active_langs.add("en_US")

    for lang_code in sorted(active_langs):
        label = _menu_label_for_lang(lang_code, uninstall=uninstall)
        if lang_code.startswith("en") or lang_code in _INSTALL_MENU_LABELS:
            finance_menu.with_context(lang=lang_code).write({"name": label})


def post_init_hook(env):
    """Configure accounting permissions and top-level Accounting menu label."""
    admin_user = env.ref("base.user_admin", raise_if_not_found=False)
    manager_group = env.ref("account.group_account_manager", raise_if_not_found=False)
    if admin_user and manager_group:
        admin_user.write({"groups_id": [(4, manager_group.id)]})

    demo_user = env.ref("base.user_demo", raise_if_not_found=False)
    user_group = env.ref("account.group_account_user", raise_if_not_found=False)
    if demo_user and user_group:
        demo_user.write({"groups_id": [(4, user_group.id)]})

    sync_accounting_menu_translations(env, uninstall=False)


def uninstall_hook(env):
    """Restore top-level menu label to Invoicing across active languages on uninstall."""
    sync_accounting_menu_translations(env, uninstall=True)
