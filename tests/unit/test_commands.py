"""Komandalar menyusi (BotCommandScope) unit testlari."""
from __future__ import annotations

from bot.utils.commands import ADMIN_ONLY_COMMANDS, DEFAULT_COMMANDS


def test_admin_commands_not_in_default_menu():
    """`/admin` va h.k. oddiy foydalanuvchi menyusida umuman ko'rinmasligi kerak."""
    default_command_names = {c.command for c in DEFAULT_COMMANDS}
    admin_command_names = {c.command for c in ADMIN_ONLY_COMMANDS}
    assert default_command_names.isdisjoint(admin_command_names)
    assert "admin" in admin_command_names
    assert "admin" not in default_command_names


def test_default_commands_include_core_user_flows():
    names = {c.command for c in DEFAULT_COMMANDS}
    assert {"start", "help", "mytasks", "delete_my_data"} <= names
