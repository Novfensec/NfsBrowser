import mimetypes
import os
import re
import time
from urllib.parse import unquote, urlparse

from kivy.app import App
from kivy.properties import StringProperty

from carbonkivy.uix.modal import CModal

from libs.android.permission import get_storage_permissions


def extract_filename(
    url: str, content_disposition: str = "", mime_type: str = ""
) -> str:
    """Derive a clean filename from Content-Disposition, URL path, or MIME type."""
    if content_disposition:
        # RFC 5987 filename*=UTF-8''...
        match_ext = re.search(
            r"filename\*\s*=\s*(?:UTF-8''|utf-8'')?([^;\r\n]+)", content_disposition
        )
        if match_ext:
            name = unquote(match_ext.group(1).strip().strip('"').strip("'"))
            if name:
                return os.path.basename(name)

        match_basic = re.search(
            r'filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;\r\n]+)',
            content_disposition,
            re.IGNORECASE,
        )
        if match_basic:
            raw_name = match_basic.group(1) or match_basic.group(2)
            name = unquote(raw_name.strip().strip('"').strip("'"))
            if name:
                return os.path.basename(name)

    parsed = urlparse(url or "")
    candidate = os.path.basename(unquote(parsed.path or ""))
    if candidate and parsed.scheme not in ("data", "blob"):
        if "." not in candidate and mime_type:
            ext = mimetypes.guess_extension(mime_type.split(";")[0].strip())
            if ext:
                return f"{candidate}{ext}"
        return candidate

    ext = ""
    if mime_type:
        ext = mimetypes.guess_extension(mime_type.split(";")[0].strip()) or ""
    return f"download_{int(time.time())}{ext}"


class DownloadRequestModal(CModal):

    filename = StringProperty()

    url = StringProperty()

    userAgent = StringProperty()

    contentDisposition = StringProperty()

    mimeType = StringProperty()

    def configure(
        self,
        url: str,
        user_agent: str = "",
        content_disposition: str = "",
        mime_type: str = "",
    ) -> None:
        self.url = url or ""
        self.userAgent = user_agent or ""
        self.contentDisposition = content_disposition or ""
        self.mimeType = mime_type or ""
        self.filename = extract_filename(
            self.url, self.contentDisposition, self.mimeType
        )

    def confirm_download(self) -> None:
        app = App.get_running_app()
        url = self.url
        user_agent = self.userAgent
        content_disposition = self.contentDisposition
        mime_type = self.mimeType
        filename = self.filename
        self.dismiss()

        if not app or not app.current_webview:
            return

        def _start_download(*args):
            app.current_webview.proceed_with_download(
                url, user_agent, content_disposition, mime_type
            )
            app.notify(
                title="Download started",
                subtitle=filename or url,
                status="Info",
            )

        storage_perms = get_storage_permissions()
        if storage_perms:
            def _on_perm_result(_perms, results):
                if all(results):
                    _start_download()
                else:
                    app.notify(
                        title="Permission required",
                        subtitle="Storage access is needed to save downloads.",
                        status="Error",
                    )

            app.request_permissions(storage_perms, callback=_on_perm_result)
        else:
            _start_download()

    def cancel_download(self) -> None:
        self.dismiss()
