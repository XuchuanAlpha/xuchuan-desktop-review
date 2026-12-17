"""Xuchuan desktop application. Double-click this file, or run: py -3.14 xuchuan_desktop.pyw."""

from xuchuan import config



# The entry file names the data directory (its own folder). Set it before importing

# the modules that read the data paths.

config.set_entry_file(__file__)

from contextlib import closing
from xuchuan import errors as _errors
from xuchuan.domain.archive import sync_requirements_file
from xuchuan.migrations import upgrade_database
from xuchuan.storage.backup import InstanceBusy
from xuchuan.storage.backup import RestoreUnresolvedError
from xuchuan.storage.backup import desktop_lock
from xuchuan.storage.backup import probe_database_isolated
from xuchuan.storage.backup import read_restore_marker
from xuchuan.storage.backup import restore_database
from xuchuan.storage.db import DatabaseDamaged
from xuchuan.storage.db import SCHEMA_VERSION
from xuchuan.storage.db import damaged
from xuchuan.storage.db import validate_database
from xuchuan.ui import strings_zh as _sz
from xuchuan.ui.app import Desktop
from xuchuan.ui.dialogs.backup import choose_restore
from xuchuan.ui.widgets import messagebox
import sqlite3
import stat
import tkinter as tk


def _has_prior_use_traces(directory):
    if config.BACKUP_DIRECTORY.exists() or config.REQUIREMENTS_FILE.exists():
        return True
    if any(directory.glob("xuchuan-before-restore-*")):
        return True
    if any(config.DATABASE.with_name(config.DATABASE.name + suffix).exists()
           for suffix in ("-wal", "-shm", "-journal")):
        return True
    return any(directory.glob(".restore-*.sqlite"))


def run_desktop(root):
    while True:
        try:
            marker = read_restore_marker(config.DATABASE)
            if marker is not None:
                if marker["valid"]:
                    raise _errors.make_error(
                        DatabaseDamaged,
                        "desktop_run_desktop_restore_unresolved",
                        _sz.UI_DESKTOP_STARTUP_UI_018,
                        archive=marker["archive"],
                    )
                raise _errors.make_error(
                    DatabaseDamaged,
                    "desktop_run_desktop_restore_marker_corrupt",
                    _sz.UI_DESKTOP_STARTUP_UI_019,
                )
            # stat distinguishes a missing file from denied or unavailable access.
            existing = True
            try:
                info = config.DATABASE.stat()
            except FileNotFoundError:
                existing = False
                config.DATABASE.parent.stat()
                if any(config.BACKUP_DIRECTORY.glob("*.sqlite")):
                    raise _errors.make_error(
                        DatabaseDamaged, "desktop_run_desktop_l40", _sz.UI_DESKTOP_STARTUP_UI_002
                    ) from None
                if _has_prior_use_traces(config.DATABASE.parent):
                    raise _errors.make_error(
                        DatabaseDamaged, "desktop_run_desktop_prior_use", _sz.UI_DESKTOP_STARTUP_UI_016
                    ) from None
            else:
                if stat.S_ISREG(info.st_mode):
                    if info.st_size == 0:
                        if any(config.BACKUP_DIRECTORY.glob("*.sqlite")):
                            raise _errors.make_error(
                                DatabaseDamaged, "desktop_run_desktop_empty_with_backups", _sz.UI_DESKTOP_STARTUP_UI_012
                            )
                        raise _errors.make_error(
                            DatabaseDamaged, "desktop_run_desktop_empty_no_backups", _sz.UI_DESKTOP_STARTUP_UI_013
                        )
                    probe_status, found_version = probe_database_isolated(config.DATABASE)
                    if probe_status == "newer_schema":
                        raise _errors.make_error(
                            DatabaseDamaged,
                            "desktop_run_desktop_newer_schema",
                            _sz.UI_DESKTOP_STARTUP_UI_015,
                            found=found_version,
                            current=SCHEMA_VERSION,
                        )
                    if probe_status == "no_tables":
                        raise _errors.make_error(
                            DatabaseDamaged, "desktop_run_desktop_no_tables", _sz.UI_DESKTOP_STARTUP_UI_014
                        )
                    if probe_status == "invalid_schema":
                        raise _errors.make_error(
                            DatabaseDamaged, "desktop_run_desktop_invalid_schema", _sz.UI_DESKTOP_STARTUP_UI_017
                        )
            with closing(sqlite3.connect(config.DATABASE)) as connection:
                validate_database(connection)
                upgrade_database(connection, existing)
                try:
                    archive_warning = sync_requirements_file(connection)
                except (OSError, UnicodeError):
                    archive_warning = _sz.UI_DESKTOP_STARTUP_UI_003
                desktop = Desktop(root, connection)
                if archive_warning:
                    desktop.archive_warning.set(archive_warning)
                root.deiconify()
                root.mainloop()
            source = desktop.restore_source
            if source is None:
                return
        except sqlite3.Error as error:
            if not damaged(error):
                messagebox.showerror(
                    _sz.UI_FLOW_APP_WINDOW_TITLE_001,
                    _sz.UI_DESKTOP_STARTUP_UI_009.format(error=error),
                    parent=root,
                )
                return
            messagebox.showwarning(
                _sz.UI_FLOW_APP_WINDOW_TITLE_001,
                _sz.UI_DESKTOP_STARTUP_UI_006.format(error=error),
                parent=root,
            )
            source = choose_restore(root)
            if source is None:
                return

        try:
            archive = restore_database(config.DATABASE, source)
        except RestoreUnresolvedError as error:
            messagebox.showerror(
                _sz.UI_DESKTOP_STARTUP_UI_004,
                _sz.UI_DESKTOP_STARTUP_UI_010.format(error=error),
                parent=root,
            )
            return
        except (OSError, sqlite3.Error, ValueError) as error:
            messagebox.showerror(
                _sz.UI_DESKTOP_STARTUP_UI_004,
                _sz.UI_DESKTOP_STARTUP_UI_010.format(error=error),
                parent=root,
            )
        else:
            message = _sz.UI_DESKTOP_STARTUP_UI_008
            if archive:
                message += _sz.UI_DESKTOP_STARTUP_UI_011.format(archive=archive)
            messagebox.showinfo(_sz.UI_DESKTOP_STARTUP_UI_005, message, parent=root)
        for widget in root.winfo_children():
            widget.destroy()


def main():
    root = tk.Tk()
    root.withdraw()
    try:
        with desktop_lock(config.DATABASE.parent):
            run_desktop(root)
    except InstanceBusy:
        messagebox.showwarning(
            _sz.UI_FLOW_APP_WINDOW_TITLE_001, _sz.UI_DESKTOP_STARTUP_UI_007, parent=root
        )
    except OSError as error:
        messagebox.showerror(
            _sz.UI_FLOW_APP_WINDOW_TITLE_001,
            _sz.UI_DESKTOP_STARTUP_UI_001.format(error=error),
            parent=root,
        )
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


if __name__ == "__main__":
    main()
