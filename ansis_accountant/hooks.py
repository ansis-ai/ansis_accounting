# -*- coding: utf-8 -*-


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

    finance_menu = env.ref("account.menu_finance", raise_if_not_found=False)
    if finance_menu:
        finance_menu.write({"name": "Accounting"})


def uninstall_hook(env):
    """Restore top-level menu label to Invoicing on uninstall."""
    finance_menu = env.ref("account.menu_finance", raise_if_not_found=False)
    if finance_menu:
        finance_menu.write({"name": "Invoicing"})
