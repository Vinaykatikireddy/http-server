#!/usr/bin/python
# -*- coding: UTF-8 -*-

"""Simple HTTP Server With Upload.
This module builds on http.server by implementing the standard GET,
HEAD, and POST requests in a fairly straightforward manner.
"""

__version__ = "1.1"
__author__ = "vinaykatikireddy"
__all__ = ["SimpleHTTPRequestHandler"]

import argparse
import base64
import binascii
import getpass
import hmac
import mimetypes
import os
import posixpath
import re
import secrets
import shutil
import signal
import ssl
import sys
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from urllib.parse import parse_qs, quote, unquote, urlencode

from multipart.exceptions import FormParserError, MultipartParseError
from multipart.multipart import FormParser, parse_options_header

BYTES_PER_MIB = 1024 * 1024
DEFAULT_MAX_UPLOAD_SIZE_MIB = None
MAX_UPLOAD_SIZE = None
SERVE_ROOT = None
MAX_DELETE_BODY_SIZE = 64 * 1024
DELETE_TOKEN = secrets.token_urlsafe(16)

PAGE_STYLE = b"""
    body {
      max-width: 760px;
      margin: 0 auto;
      padding: 24px 16px 40px;
      color: #24292f;
      background: #ffffff;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      font-size: 16px;
      line-height: 1.5;
    }
    h2 {
      margin: 0 0 12px;
      font-size: 1.4rem;
      font-weight: 600;
    }
    hr {
      margin: 16px 0;
      border: 0;
      border-top: 1px solid #d8dee4;
    }
    form.upload-form {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      padding: 14px;
      background: #f6f8fa;
      border: 1px solid #d8dee4;
      border-radius: 6px;
    }
    .progress {
      height: 10px;
      margin-top: 10px;
      overflow: hidden;
      background: #eaeef2;
      border-radius: 5px;
    }
    .progress-bar {
      width: 0;
      height: 100%;
      background: #2563eb;
      transition: width 0.1s linear;
    }
    #upload-status {
      display: block;
      margin-top: 4px;
      color: #57606a;
      font-size: 0.9rem;
    }
    form.delete-form {
      display: inline;
      margin: 0;
      padding: 0;
      background: none;
      border: 0;
    }
    button.delete-button {
      padding: 3px 9px;
      color: #b42318;
      background: #ffffff;
      border: 1px solid #f0b4ae;
      border-radius: 4px;
      font: inherit;
      font-size: 0.85rem;
      cursor: pointer;
    }
    button.delete-button:hover {
      background: #fef2f2;
    }
    input[type="file"] {
      flex: 1 1 240px;
      min-width: 0;
      font: inherit;
    }
    input[type="submit"] {
      padding: 7px 14px;
      color: #ffffff;
      background: #2563eb;
      border: 1px solid #1d4ed8;
      border-radius: 5px;
      font: inherit;
      cursor: pointer;
    }
    input[type="submit"]:hover {
      background: #1d4ed8;
    }
    button.cancel-button {
      padding: 7px 14px;
      color: #b42318;
      background: #ffffff;
      border: 1px solid #f0b4ae;
      border-radius: 5px;
      font: inherit;
      cursor: pointer;
    }
    button.cancel-button:hover {
      background: #fef2f2;
    }
    ul {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    li {
      display: flex;
      gap: 8px;
      align-items: center;
      justify-content: space-between;
      padding: 8px 4px;
      border-bottom: 1px solid #eaeef2;
    }
    li:last-child {
      border-bottom: 0;
    }
    li a {
      flex: 1;
    }
    a {
      color: #1a5fb4;
      text-decoration: none;
    }
    a:hover {
      text-decoration: underline;
    }
    strong {
      font-weight: 600;
    }
    .success {
      color: #1a7f37;
    }
    .failure {
      color: #cf222e;
    }
    .notice {
      margin: 0 0 14px;
      padding: 10px 14px;
      border: 1px solid;
      border-radius: 6px;
      font-size: 0.95rem;
    }
    .notice.success {
      color: #1a7f37;
      background: #ecfdf3;
      border-color: #abefc6;
    }
    .notice.failure {
      color: #b42318;
      background: #fef3f2;
      border-color: #fecdca;
    }
    small {
      color: #57606a;
    }
"""

UPLOAD_SCRIPT = b"""
<script>
(function () {
  var form = document.querySelector("form.upload-form");
  if (!form || !window.FormData || !window.XMLHttpRequest) {
    return;
  }
  var progress = document.getElementById("upload-progress");
  var bar = progress ? progress.querySelector(".progress-bar") : null;
  var status = document.getElementById("upload-status");
  var cancel = document.getElementById("upload-cancel");
  var submit = form.querySelector('input[type="submit"]');
  var activeXhr = null;

  function finishUpload() {
    activeXhr = null;
    if (submit) {
      submit.disabled = false;
    }
    if (cancel) {
      cancel.hidden = true;
    }
  }

  if (cancel) {
    cancel.addEventListener("click", function () {
      if (activeXhr) {
        activeXhr.abort();
      }
    });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (activeXhr) {
      return;
    }
    var xhr = new XMLHttpRequest();
    activeXhr = xhr;
    xhr.open("POST", form.getAttribute("action") || window.location.href);
    if (progress) {
      progress.hidden = false;
      if (bar) {
        bar.style.width = "0%";
      }
    }
    if (status) {
      status.textContent = "Uploading... 0%";
    }
    if (cancel) {
      cancel.hidden = false;
    }
    if (submit) {
      submit.disabled = true;
    }
    xhr.upload.addEventListener("progress", function (progressEvent) {
      if (!progressEvent.lengthComputable || activeXhr !== xhr) {
        return;
      }
      var percent = Math.round((progressEvent.loaded / progressEvent.total) * 100);
      if (bar) {
        bar.style.width = percent + "%";
      }
      if (status) {
        status.textContent = "Uploading... " + percent + "%";
      }
    });
    xhr.addEventListener("abort", function () {
      if (activeXhr !== xhr) {
        return;
      }
      finishUpload();
      if (bar) {
        bar.style.width = "0%";
      }
      if (status) {
        status.textContent = "Upload cancelled.";
      }
    });
    xhr.addEventListener("load", function () {
      if (activeXhr !== xhr) {
        return;
      }
      if (xhr.status >= 200 && xhr.status < 400) {
        window.location.assign(xhr.responseURL || window.location.href);
        return;
      }
      finishUpload();
      if (status) {
        status.textContent = "Upload failed (" + xhr.status + ").";
      }
    });
    xhr.addEventListener("error", function () {
      if (activeXhr !== xhr) {
        return;
      }
      finishUpload();
      if (status) {
        status.textContent = "Upload failed.";
      }
    });
    xhr.send(new FormData(form));
  });
})();
</script>
"""

CONNECTION_ERRORS = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)


class SimpleHTTPRequestHandler(BaseHTTPRequestHandler):
    """Simple HTTP request handler with GET/HEAD/POST commands.
    This serves files from the current directory and any of its
    subdirectories.  The MIME type for files is determined by
    calling the .guess_type() method. And can receive file uploaded
    by client.
    The GET/HEAD/POST requests are identical except that the HEAD
    request omits the actual contents of the file.
    """

    server_version = "simple_http_server/" + __version__
    max_upload_size = MAX_UPLOAD_SIZE
    upload_only = False
    no_upload = False
    allow_delete = False
    auth_credentials = None
    delete_token = DELETE_TOKEN
    rate_limit_per_minute = None
    _rate_limit_requests = {}
    _rate_limit_lock = threading.Lock()

    def handle(self):
        try:
            BaseHTTPRequestHandler.handle(self)
        except CONNECTION_ERRORS:
            self.close_connection = True

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.rate_limit_per_minute is not None and self.is_rate_limited():
            self.close_connection = True
            self.send_error(429, "Request rate limit exceeded")
            return False
        return True

    def is_rate_limited(self):
        now = time.monotonic()
        client = self.client_address[0]
        with self._rate_limit_lock:
            for address, timestamps in list(self._rate_limit_requests.items()):
                while timestamps and timestamps[0] <= now - 60:
                    timestamps.pop(0)
                if not timestamps:
                    del self._rate_limit_requests[address]
            timestamps = self._rate_limit_requests.setdefault(client, [])
            if len(timestamps) >= self.rate_limit_per_minute:
                return True
            timestamps.append(now)
            return False

    def check_auth(self):
        if self.auth_credentials is None:
            return True
        header = self.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                decoded = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
            except (ValueError, binascii.Error, UnicodeDecodeError):
                decoded = None
            expected = "%s:%s" % self.auth_credentials
            if decoded is not None and hmac.compare_digest(decoded, expected):
                return True
        self.send_auth_required()
        return False

    def send_auth_required(self):
        body = (
            b'<!DOCTYPE html><html><head><meta charset="utf-8">'
            b"<title>Authentication required</title></head>"
            b"<body><h2>Authentication required</h2></body></html>\n"
        )
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="simple_http_server"')
        self.send_header("Content-Type", "text/html;charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        """Serve a GET request."""
        if not self.check_auth():
            return
        fd = self.send_head()
        if fd:
            shutil.copyfileobj(fd, self.wfile)
            fd.close()

    def do_HEAD(self):
        """Serve a HEAD request."""
        if not self.check_auth():
            return
        fd = self.send_head()
        if fd:
            fd.close()

    def do_POST(self):
        """Serve a POST request."""
        if not self.check_auth():
            return
        content_type = self.headers.get("Content-Type", "")
        if content_type.lower().startswith("application/x-www-form-urlencoded"):
            self.handle_delete()
            return
        if self.no_upload:
            self.close_connection = True
            self.send_response(405)
            self.send_header("Allow", "GET, HEAD")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.is_upload_too_large():
            self.close_connection = True
            self.send_error(
                413,
                "Upload exceeds the %d MiB limit" % (self.max_upload_size // BYTES_PER_MIB),
            )
            return
        r, info = self.deal_post_data()
        print(r, info, "by: ", self.client_address)
        if not r:
            self.close_connection = True
        self.send_notice_redirect(r, info)

    def send_notice_redirect(self, success, message):
        base = self.path.split("?", 1)[0].split("#", 1)[0]
        if not base.startswith("/"):
            base = "/" + base
        if not base.endswith("/"):
            base += "/"
        query = urlencode({
            "notice": message,
            "notice_type": "success" if success else "failure",
        })
        self.send_response(303)
        self.send_header("Location", base + "?" + query)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_delete(self):
        if not self.allow_delete or self.upload_only:
            self.close_connection = True
            self.send_error(403, "Delete is disabled")
            return
        content_length = self.headers.get("content-length")
        try:
            length = int(content_length) if content_length else -1
        except ValueError:
            length = -1
        if length < 0:
            self.close_connection = True
            self.send_error(400, "Invalid content-length header")
            return
        if length > MAX_DELETE_BODY_SIZE:
            self.close_connection = True
            self.send_error(413, "Delete request is too large")
            return
        body = self.rfile.read(length)
        params = parse_qs(body.decode("utf-8", "replace"))
        action = params.get("action", [""])[0]
        token = params.get("token", [""])[0]
        filename = params.get("filename", [""])[0]
        if action != "delete" or not hmac.compare_digest(token, self.delete_token):
            self.send_notice_redirect(False, "Invalid delete request")
            return
        filename = sanitize_upload_filename(filename)
        if not filename:
            self.send_notice_redirect(False, "Unsafe file name")
            return
        directory = translate_path(self.path)
        if not is_path_within_root(directory) or not os.path.isdir(directory):
            self.send_notice_redirect(False, "Delete target is not a directory")
            return
        target = os.path.join(directory, filename)
        if os.path.islink(target) or not os.path.isfile(target):
            self.send_notice_redirect(False, "Only regular files can be deleted")
            return
        try:
            os.remove(target)
        except OSError:
            self.send_notice_redirect(
                False, "Can't delete file, do you have permission to delete?"
            )
            return
        print("Deleted", filename, "by: ", self.client_address)
        self.send_notice_redirect(True, "File '%s' deleted." % filename)

    def is_upload_too_large(self):
        if self.max_upload_size is None:
            return False
        content_length = self.headers.get('content-length')
        if not content_length:
            return False
        try:
            return int(content_length) > self.max_upload_size
        except ValueError:
            return False

    def deal_post_data(self):
        content_type = self.headers.get("Content-Type", "")
        try:
            media_type, options = parse_options_header(content_type)
        except ValueError:
            return False, "Invalid multipart Content-Type"
        if media_type.lower() != b"multipart/form-data":
            return False, "Content-Type must be multipart/form-data"
        boundary = options.get(b"boundary")
        if not boundary:
            return False, "Upload boundary is missing"
        content_length = self.headers.get('content-length')
        if not content_length:
            return False, "Missing content-length header"
        try:
            remaining = int(content_length)
        except ValueError:
            return False, "Invalid content-length header"
        if remaining < 0:
            return False, "Invalid content-length header"
        if self.max_upload_size is not None and remaining > self.max_upload_size:
            return False, "Upload exceeds the %d byte limit" % self.max_upload_size
        directory = translate_path(self.path)
        if not is_path_within_root(directory) or not os.path.isdir(directory):
            return False, "Upload target is not a directory"

        parsed_files = []
        multipart_ended = [False]

        def collect_file(uploaded_file):
            parsed_files.append(uploaded_file)

        def on_end():
            multipart_ended[0] = True

        uploaded_paths = []
        try:
            parser = FormParser(
                media_type.decode("ascii"),
                None,
                collect_file,
                on_end=on_end,
                boundary=boundary,
                config={
                    "MAX_BODY_SIZE": remaining,
                    "MAX_MEMORY_FILE_SIZE": BYTES_PER_MIB,
                    "UPLOAD_DELETE_TMP": True,
                },
            )
            try:
                while remaining:
                    chunk = self.rfile.read(min(64 * 1024, remaining))
                    if not chunk:
                        return False, "Unexpected end of data."
                    parser.write(chunk)
                    remaining -= len(chunk)
                parser.finalize()
            except (FormParserError, MultipartParseError, ValueError, OSError) as error:
                self.close_connection = True
                return False, "Invalid multipart data: %s" % error
            if not multipart_ended[0]:
                return False, "Malformed multipart body"

            files_to_save = []
            for uploaded_file in parsed_files:
                if uploaded_file.field_name != b"file":
                    return False, "Can't find out file name..."
                if uploaded_file.file_name in (None, b""):
                    continue
                try:
                    filename = uploaded_file.file_name.decode("utf-8")
                except UnicodeDecodeError:
                    return False, "Unsafe upload file name"
                filename = sanitize_upload_filename(filename)
                if not filename:
                    return False, "Unsafe upload file name"
                files_to_save.append((filename, uploaded_file))

            if not files_to_save:
                return False, "No files uploaded"

            try:
                for filename, uploaded_file in files_to_save:
                    target = os.path.join(directory, filename)
                    while True:
                        while os.path.lexists(target):
                            target += "_"
                        try:
                            descriptor = os.open(
                                target,
                                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                                0o666,
                            )
                            break
                        except FileExistsError:
                            target += "_"
                    uploaded_paths.append(target)
                    with os.fdopen(descriptor, "wb") as output:
                        uploaded_file.file_object.seek(0)
                        shutil.copyfileobj(uploaded_file.file_object, output)
            except OSError as error:
                cleanup_errors = remove_uploaded_files(uploaded_paths)
                message = "Can't write uploaded file: %s" % error
                if cleanup_errors:
                    message += "; could not remove partial file(s): %s" % ", ".join(cleanup_errors)
                return False, message

            if len(uploaded_paths) == 1:
                return True, "File '%s' upload success!" % os.path.basename(uploaded_paths[0])
            return True, "%d files upload success!" % len(uploaded_paths)
        finally:
            for uploaded_file in parsed_files:
                try:
                    uploaded_file.close()
                except OSError as error:
                    print("Could not clean up temporary upload: %s" % error)

    def send_head(self):
        """Common code for GET and HEAD commands.
        This sends the response code and MIME headers.
        Return value is either a file object (which has to be copied
        to the output file by the caller unless the command was HEAD,
        and must be closed by the caller under all circumstances), or
        None, in which case the caller has nothing further to do.
        """
        path = translate_path(self.path)
        if not is_path_within_root(path):
            self.send_error(404, "File not found")
            return None
        if os.path.isdir(path):
            url_path = self.path.split("?", 1)[0].split("#", 1)[0]
            if not url_path.endswith('/'):
                # redirect browser - doing basically what apache does
                suffix = self.path[len(url_path):]
                self.send_response(301)
                self.send_header("Location", url_path + "/" + suffix)
                self.end_headers()
                return None
            if self.upload_only:
                return self.list_directory(path)
            for index in "index.html", "index.htm":
                index = os.path.join(path, index)
                if os.path.exists(index):
                    path = index
                    break
            else:
                return self.list_directory(path)
            if not is_path_within_root(path):
                self.send_error(404, "File not found")
                return None
        elif self.upload_only:
            # Do not reveal or serve existing files in upload-only mode.
            self.send_error(404, "File not found")
            return None
        content_type = self.guess_type(path)
        try:
            # Always read in binary mode. Opening files in text mode may cause
            # newline translations, making the actual size of the content
            # transmitted *less* than the content-length!
            f = open(path, 'rb')
        except IOError:
            self.send_error(404, "File not found")
            return None
        self.send_response(200)
        self.send_header("Content-type", content_type)
        fs = os.fstat(f.fileno())
        self.send_header("Content-Length", str(fs[6]))
        self.send_header("Last-Modified", self.date_time_string(fs.st_mtime))
        self.end_headers()
        return f

    def list_directory(self, path):
        """Helper to produce a directory listing (absent index.html).
        Return value is either a file object, or None (indicating an
        error).  In either case, the headers are sent, making the
        interface the same as for send_head().
        """
        if self.upload_only:
            list_dir = []
        else:
            try:
                list_dir = os.listdir(path)
            except os.error:
                self.send_error(404, "No permission to list directory")
                return None
            list_dir.sort(key=lambda a: a.lower())
        f = BytesIO()
        display_path = html_escape(unquote(self.path.split("?", 1)[0].split("#", 1)[0]))
        notice = get_notice(self.path)
        f.write(b'<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 3.2 Final//EN">')
        f.write(b"<html>\n<head>\n<meta charset=\"utf-8\">\n")
        f.write(b"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n")
        f.write(b"<title>Directory listing for %s</title>\n<style>" % display_path.encode('utf-8'))
        f.write(PAGE_STYLE)
        f.write(b"</style>\n</head>\n")
        f.write(b"<body>\n<h2>Directory listing for %s</h2>\n" % display_path.encode('utf-8'))
        if notice:
            success, message = notice
            f.write(b'<div class="notice %s" role="status">' % (b"success" if success else b"failure"))
            f.write(html_escape(message).encode('utf-8'))
            f.write(b"</div>\n")
        f.write(b"<hr>\n")
        upload_enabled = not self.no_upload
        if upload_enabled:
            f.write(b'<form class="upload-form" ENCTYPE="multipart/form-data" method="post">')
            f.write(b"<input name=\"file\" type=\"file\" multiple/>")
            f.write(b"<input type=\"submit\" value=\"upload\"/>")
            f.write(b'<button type="button" id="upload-cancel" class="cancel-button" hidden>Cancel</button></form>\n')
            f.write(b'<div id="upload-progress" class="progress" hidden><div class="progress-bar"></div></div>\n')
            f.write(b'<span id="upload-status"></span>\n')
            f.write(b"<hr>\n")
        if not self.upload_only:
            can_delete = self.allow_delete and not self.upload_only
            delete_token = html_escape(self.delete_token).encode('utf-8')
            f.write(b"<ul>\n")
            if not is_root_directory(path):
                f.write(b'<li><a href="../">../</a></li>\n')
            for name in list_dir:
                fullname = os.path.join(path, name)
                display_name = linkname = name
                # Append / for directories or @ for symbolic links
                if os.path.isdir(fullname):
                    display_name = name + "/"
                    linkname = name + "/"
                if os.path.islink(fullname):
                    display_name = name + "@"
                    # Note: a link to a directory displays with @ and links with /
                f.write(b'<li><a href="%s">%s</a>' % (quote(linkname).encode('utf-8'), html_escape(display_name).encode('utf-8')))
                if can_delete and not os.path.islink(fullname) and os.path.isfile(fullname):
                    f.write(b'<form method="post" class="delete-form">')
                    f.write(b'<input type="hidden" name="action" value="delete"/>')
                    f.write(b'<input type="hidden" name="token" value="' + delete_token + b'"/>')
                    f.write(b'<input type="hidden" name="filename" value="' + html_escape(name).encode('utf-8') + b'"/>')
                    f.write(b"<button type=\"submit\" class=\"delete-button\" onclick=\"return confirm('Delete this file?')\">Delete</button>")
                    f.write(b"</form>")
                f.write(b"</li>\n")
            f.write(b"</ul>\n<hr>\n")
        if upload_enabled:
            f.write(UPLOAD_SCRIPT)
        f.write(b"</body>\n</html>\n")
        length = f.tell()
        f.seek(0)
        self.send_response(200)
        self.send_header("Content-type", "text/html;charset=utf-8")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        return f

    def guess_type(self, path):
        """Guess the type of a file.
        Argument is a PATH (a filename).
        Return value is a string of the form type/subtype,
        usable for a MIME Content-type header.
        The default implementation looks the file's extension
        up in the table self.extensions_map, using application/octet-stream
        as a default; however it would be permissible (if
        slow) to look inside the data to make a better guess.
        """

        base, ext = posixpath.splitext(path)
        if ext in self.extensions_map:
            return self.extensions_map[ext]
        ext = ext.lower()
        if ext in self.extensions_map:
            return self.extensions_map[ext]
        else:
            return self.extensions_map['']

    if not mimetypes.inited:
        mimetypes.init()  # try to read system mime.types
    extensions_map = mimetypes.types_map.copy()
    extensions_map.update({
        '': 'application/octet-stream',  # Default
        '.py': 'text/plain',
        '.c': 'text/plain',
        '.h': 'text/plain',
    })


def html_escape(value):
    """Escape user-controlled text for safe HTML output."""
    return escape(value, quote=True)


def get_notice(path):
    """Return (success, message) from the notice query, or None."""
    if "?" not in path:
        return None
    query = path.split("?", 1)[1].split("#", 1)[0]
    params = parse_qs(query)
    message = params.get("notice", [""])[0]
    if not message:
        return None
    return params.get("notice_type", [""])[0] == "success", message


def get_root_directory():
    """Return the directory being served."""
    if SERVE_ROOT:
        return os.path.realpath(SERVE_ROOT)
    return os.path.realpath(os.getcwd())


def is_path_within_root(path):
    """Return whether PATH resolves to the served directory or a child."""
    root = os.path.normcase(os.path.realpath(get_root_directory()))
    resolved = os.path.normcase(os.path.realpath(path))
    try:
        return os.path.commonpath((root, resolved)) == root
    except ValueError:
        return False


def remove_uploaded_files(paths):
    """Remove partial uploads and return any paths that could not be removed."""
    failed = []
    for path in paths:
        try:
            os.remove(path)
        except OSError as error:
            failed.append("%s (%s)" % (path, error))
    return failed


def is_root_directory(path):
    """Return True when PATH is the served root directory."""
    return os.path.normcase(os.path.realpath(path)) == os.path.normcase(
        os.path.realpath(get_root_directory())
    )


def sanitize_upload_filename(filename):
    """Return a safe upload filename, or None when the name is unsafe."""
    filename = filename.replace('\x00', '').strip()
    normalized = filename.replace('\\', '/')
    drive, filename_without_drive = os.path.splitdrive(filename)
    if drive or filename_without_drive != filename:
        return None
    if re.match(r'^[A-Za-z]:', filename):
        return None
    if '/' in normalized:
        return None
    if filename in ('', os.curdir, os.pardir):
        return None
    return filename


def translate_path(path):
    """Translate a /-separated PATH to the local filename syntax.
    Components that mean special things to the local file system
    (e.g. drive or directory names) are ignored.  (XXX They should
    probably be diagnosed.)
    """
    # abandon query parameters
    path = path.split('?', 1)[0]
    path = path.split('#', 1)[0]
    path = posixpath.normpath(unquote(path))
    words = path.split('/')
    words = filter(None, words)
    path = get_root_directory()
    for word in words:
        drive, word = os.path.splitdrive(word)
        head, word = os.path.split(word)
        if word in (os.curdir, os.pardir):
            continue
        path = os.path.join(path, word)
    return os.path.realpath(path)


def signal_handler(signal, frame):
    print("You choose to stop me.")
    exit()

def positive_int(value):
    try:
        result = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("%s is not an integer" % value)
    if result <= 0:
        raise argparse.ArgumentTypeError("%s is not a positive integer" % value)
    return result


def valid_port(value):
    try:
        result = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("%s is not an integer" % value)
    if not 1 <= result <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return result


def existing_directory(value):
    path = os.path.abspath(os.path.expanduser(value))
    if not os.path.isdir(path):
        raise argparse.ArgumentTypeError("%s is not an existing directory" % value)
    return path


def resolve_auth_credentials(username, environ=None, prompt=getpass.getpass):
    environ = os.environ if environ is None else environ
    username = username or environ.get("HTTP_SERVER_USERNAME")
    password = environ.get("HTTP_SERVER_PASSWORD")
    if username is None and password is None:
        return None
    if not username:
        raise ValueError("username is required when setting HTTP_SERVER_PASSWORD")
    if password is None:
        password = prompt("HTTP Basic authentication password: ")
    if not password:
        raise ValueError("authentication password must not be empty")
    return username, password


def _argparse():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--bind', '-b', metavar='ADDRESS', default='127.0.0.1', help='Specify alternate bind address [default: 127.0.0.1]')
    parser.add_argument('--directory', '-dir', metavar='PATH', type=existing_directory, help='Directory to serve [default: current working directory]')
    parser.add_argument('--auth-user', metavar='USER', help='Require HTTP Basic authentication; password comes from HTTP_SERVER_PASSWORD or a prompt')
    parser.add_argument('--allow-delete', '-d', action='store_true', help='Allow deleting regular files from directory listings')
    parser.add_argument('--max-upload-size', metavar='MIB', default=DEFAULT_MAX_UPLOAD_SIZE_MIB, type=positive_int, help='Maximum upload request size in MiB [default: unlimited]')
    parser.add_argument('--rate-limit', metavar='REQUESTS', type=positive_int, help='Maximum requests per client IP per minute [default: unlimited]')
    parser.add_argument('--tls-cert', metavar='PATH', help='TLS certificate file (requires --tls-key)')
    parser.add_argument('--tls-key', metavar='PATH', help='TLS private key file (requires --tls-cert)')
    upload_modes = parser.add_mutually_exclusive_group()
    upload_modes.add_argument('--upload-only', '-u', action='store_true', help='Only show the upload form; do not list or serve existing files')
    upload_modes.add_argument('--no-upload', '-n', action='store_true', help='Disable uploads; only list and serve existing files')
    parser.add_argument('--version', '-v', action='version', version=__version__)
    parser.add_argument('port', action='store', default=8080, type=valid_port, nargs='?', help='Specify alternate port [default: 8080]')
    args = parser.parse_args()
    if args.upload_only and args.allow_delete:
        parser.error("--allow-delete cannot be used with --upload-only")
    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("--tls-cert and --tls-key must be used together")
    return args

def main():
    global SERVE_ROOT
    args = _argparse()
    # print(args)
    try:
        auth_credentials = resolve_auth_credentials(args.auth_user)
    except ValueError as error:
        raise SystemExit(str(error))
    server_address = (args.bind, args.port)
    if args.max_upload_size is None:
        SimpleHTTPRequestHandler.max_upload_size = None
    else:
        SimpleHTTPRequestHandler.max_upload_size = args.max_upload_size * BYTES_PER_MIB
    SimpleHTTPRequestHandler.upload_only = args.upload_only
    SimpleHTTPRequestHandler.no_upload = args.no_upload
    SimpleHTTPRequestHandler.allow_delete = args.allow_delete
    SimpleHTTPRequestHandler.auth_credentials = auth_credentials
    SimpleHTTPRequestHandler.rate_limit_per_minute = args.rate_limit
    SimpleHTTPRequestHandler._rate_limit_requests.clear()
    if args.allow_delete:
        SimpleHTTPRequestHandler.delete_token = secrets.token_urlsafe(16)
    SERVE_ROOT = args.directory
    context = None
    if args.tls_cert and args.tls_key:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.tls_cert, args.tls_key)
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    httpd = ThreadingHTTPServer(server_address, SimpleHTTPRequestHandler)
    scheme = "http"
    if context:
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        scheme = "https"
    server = httpd.socket.getsockname()
    print("server_version: " + SimpleHTTPRequestHandler.server_version + ", python_version: " + SimpleHTTPRequestHandler.sys_version)
    print("sys encoding: " + sys.getdefaultencoding())
    print("Serving directory: " + get_root_directory())
    print("Serving " + scheme + " on: " + str(server[0]) + ", port: " + str(server[1]) + " ... (" + scheme + "://" + server[0] + ":" + str(server[1]) + "/)")
    httpd.serve_forever()

if __name__ == '__main__':
    main()
