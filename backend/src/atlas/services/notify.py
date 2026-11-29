"""In-app notifications, mirrored to a Windows desktop toast when available."""

from __future__ import annotations

import base64
import subprocess
import sys

from sqlalchemy.orm import Session

from atlas.models import Notification

DESKTOP_ENABLED = True  # tests switch this off


def notify(session: Session, kind: str, title: str, body: str = "", link: str | None = None,
           desktop: bool = True, commit: bool = True) -> Notification:
    n = Notification(kind=kind, title=title[:200], body=body, link=link)
    session.add(n)
    if commit:
        session.commit()
    if desktop and DESKTOP_ENABLED:
        _toast(title, body)
    return n


def _toast(title: str, body: str) -> None:
    if sys.platform != "win32":
        return
    # Values are passed base64-encoded so no user/email text is ever interpreted by the shell.
    t = base64.b64encode(title[:120].encode()).decode()
    b = base64.b64encode(body[:240].encode()).decode()
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
        "$d=[Text.Encoding]::UTF8;"
        f"$t=$d.GetString([Convert]::FromBase64String('{t}'));"
        f"$b=$d.GetString([Convert]::FromBase64String('{b}'));"
        "$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$n=$x.GetElementsByTagName('text');"
        "$n.Item(0).AppendChild($x.CreateTextNode($t)) | Out-Null;"
        "$n.Item(1).AppendChild($x.CreateTextNode($b)) | Out-Null;"
        "$toast=[Windows.UI.Notifications.ToastNotification]::new($x);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($toast)"
    )
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        pass
