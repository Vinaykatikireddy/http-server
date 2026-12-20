import base64
import os
from io import BytesIO
import http.client
import shutil
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import http_server


class HelperFunctionTests(unittest.TestCase):
    def test_sanitize_upload_filename_accepts_plain_names(self):
        self.assertEqual(
            http_server.sanitize_upload_filename("example.txt"),
            "example.txt",
        )

    def test_sanitize_upload_filename_rejects_paths(self):
        unsafe_names = [
            "../secret.txt",
            "/tmp/secret.txt",
            "nested/secret.txt",
            r"nested\secret.txt",
            r"C:\secret.txt",
            "C:secret.txt",
            ".",
            "..",
            "",
        ]
        for name in unsafe_names:
            self.assertIsNone(http_server.sanitize_upload_filename(name))

    def test_html_escape_escapes_quotes_and_tags(self):
        self.assertEqual(
            http_server.html_escape('<a href="x">'),
            '&lt;a href=&quot;x&quot;&gt;',
        )

    def test_is_root_directory(self):
        old_cwd = os.getcwd()
        temp_dir = tempfile.mkdtemp()
        try:
            os.chdir(temp_dir)
            subdir = os.path.join(temp_dir, "sub")
            os.mkdir(subdir)
            self.assertTrue(http_server.is_root_directory(temp_dir))
            self.assertFalse(http_server.is_root_directory(subdir))
        finally:
            os.chdir(old_cwd)
            shutil.rmtree(temp_dir)

    def test_translate_path_stays_under_current_directory(self):
        old_cwd = os.getcwd()
        temp_dir = tempfile.mkdtemp()
        try:
            os.chdir(temp_dir)
            try:
                translated = http_server.translate_path("/../../safe.txt")
            finally:
                os.chdir(old_cwd)
        finally:
            shutil.rmtree(temp_dir)
        self.assertEqual(
            os.path.realpath(translated),
            os.path.realpath(os.path.join(temp_dir, "safe.txt")),
        )


class DummyUploadHandler(object):
    max_upload_size = http_server.MAX_UPLOAD_SIZE

    def __init__(
        self,
        body,
        content_length=None,
        content_type='multipart/form-data; boundary=test-boundary',
        path='/',
    ):
        self.headers = {
            'Content-Type': content_type,
            'content-length': str(len(body) if content_length is None else content_length),
        }
        self.rfile = BytesIO(body)
        self.path = path

    def deal_post_data(self):
        return http_server.SimpleHTTPRequestHandler.deal_post_data(self)


class UploadParsingTests(unittest.TestCase):
    boundary = b'test-boundary'

    def make_body(self, filename, content, include_content_type=False, close=True):
        headers = [
            b'--' + self.boundary,
            b'Content-Disposition: form-data; name="file"; filename="' + filename + b'"',
        ]
        if include_content_type:
            headers.append(b'Content-Type: application/octet-stream')
        headers.append(b'')
        terminator = b'--' + self.boundary + (b'--' if close else b'')
        return b'\r\n'.join(headers) + b'\r\n' + content + b'\r\n' + terminator + b'\r\n'

    def make_batch_body(self, files):
        body = []
        for filename, content in files:
            body.extend([
                b'--' + self.boundary,
                b'Content-Disposition: form-data; name="file"; filename="' + filename + b'"',
                b'',
                content,
            ])
        body.append(b'--' + self.boundary + b'--')
        return b'\r\n'.join(body) + b'\r\n'

    def run_upload(self, body, content_length=None):
        old_cwd = os.getcwd()
        temp_dir = tempfile.mkdtemp()
        try:
            os.chdir(temp_dir)
            handler = DummyUploadHandler(body, content_length=content_length)
            result = handler.deal_post_data()
            files = {}
            for name in os.listdir(temp_dir):
                with open(os.path.join(temp_dir, name), 'rb') as uploaded:
                    files[name] = uploaded.read()
            return result, files
        finally:
            os.chdir(old_cwd)
            shutil.rmtree(temp_dir)

    def test_upload_without_part_content_type_preserves_file_content(self):
        body = self.make_body(b'example.txt', b'first line\r\nsecond line')

        result, files = self.run_upload(body)

        self.assertTrue(result[0], result[1])
        self.assertEqual(files, {'example.txt': b'first line\r\nsecond line'})

    def test_upload_content_may_contain_boundary_text(self):
        body = self.make_body(
            b'example.txt',
            b'before\r\nnot a delimiter: --test-boundary\r\nafter',
        )

        result, files = self.run_upload(body)

        self.assertTrue(result[0], result[1])
        self.assertEqual(
            files,
            {'example.txt': b'before\r\nnot a delimiter: --test-boundary\r\nafter'},
        )

    def test_interrupted_upload_fails_and_removes_partial_file(self):
        body = b'\r\n'.join([
            b'--' + self.boundary,
            b'Content-Disposition: form-data; name="file"; filename="partial.txt"',
            b'',
            b'partial content without closing boundary',
        ])

        result, files = self.run_upload(body, content_length=len(body) + 20)

        self.assertFalse(result[0])
        self.assertEqual(result[1], 'Unexpected end of data.')
        self.assertEqual(files, {})

    def test_upload_accepts_multiple_files(self):
        body = self.make_batch_body([
            (b'one.txt', b'one'),
            (b'two.txt', b'two'),
        ])

        result, files = self.run_upload(body)

        self.assertTrue(result[0], result[1])
        self.assertEqual(result[1], '2 files upload success!')
        self.assertEqual(files, {'one.txt': b'one', 'two.txt': b'two'})

    def test_upload_keeps_duplicate_batch_names_unique(self):
        body = self.make_batch_body([
            (b'example.txt', b'first'),
            (b'example.txt', b'second'),
        ])

        result, files = self.run_upload(body)

        self.assertTrue(result[0], result[1])
        self.assertEqual(files, {'example.txt': b'first', 'example.txt_': b'second'})

    def test_upload_without_selected_files_fails(self):
        body = self.make_batch_body([
            (b'', b''),
        ])

        result, files = self.run_upload(body)

        self.assertFalse(result[0])
        self.assertEqual(result[1], 'No files uploaded')
        self.assertEqual(files, {})


class ArgumentParserTests(unittest.TestCase):
    def test_default_bind_is_localhost(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py"]
        try:
            args = http_server._argparse()
        finally:
            sys.argv = old_argv
        self.assertEqual(args.bind, "127.0.0.1")
        self.assertEqual(args.port, 8080)
        self.assertIsNone(args.max_upload_size)

    def test_custom_max_upload_size(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--max-upload-size", "1024"]
        try:
            args = http_server._argparse()
        finally:
            sys.argv = old_argv
        self.assertEqual(args.max_upload_size, 1024)

    def test_max_upload_size_must_be_positive(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--max-upload-size", "0"]
        try:
            with self.assertRaises(SystemExit):
                http_server._argparse()
        finally:
            sys.argv = old_argv

    def test_upload_only_flag(self):
        for flag in ("--upload-only", "-u"):
            old_argv = sys.argv
            sys.argv = ["http_server.py", flag]
            try:
                args = http_server._argparse()
            finally:
                sys.argv = old_argv
            self.assertTrue(args.upload_only)

    def test_upload_only_is_disabled_by_default(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py"]
        try:
            args = http_server._argparse()
        finally:
            sys.argv = old_argv
        self.assertFalse(args.upload_only)
        self.assertFalse(args.no_upload)

    def test_no_upload_flag(self):
        for flag in ("--no-upload", "-n"):
            old_argv = sys.argv
            sys.argv = ["http_server.py", flag]
            try:
                args = http_server._argparse()
            finally:
                sys.argv = old_argv
            self.assertTrue(args.no_upload)

    def test_upload_only_and_no_upload_are_mutually_exclusive(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--upload-only", "--no-upload"]
        try:
            with self.assertRaises(SystemExit):
                http_server._argparse()
        finally:
            sys.argv = old_argv

    def test_directory_option(self):
        temp_dir = tempfile.mkdtemp()
        try:
            for flag in ("--directory", "-dir"):
                old_argv = sys.argv
                sys.argv = ["http_server.py", flag, temp_dir]
                try:
                    args = http_server._argparse()
                finally:
                    sys.argv = old_argv
                self.assertEqual(args.directory, os.path.abspath(temp_dir))
        finally:
            shutil.rmtree(temp_dir)

    def test_directory_option_requires_existing_directory(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--directory", "/path/that/does/not/exist"]
        try:
            with self.assertRaises(SystemExit):
                http_server._argparse()
        finally:
            sys.argv = old_argv

    def test_auth_option(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--auth", "user:pass"]
        try:
            args = http_server._argparse()
        finally:
            sys.argv = old_argv
        self.assertEqual(args.auth, ("user", "pass"))

    def test_auth_option_rejects_invalid_values(self):
        for value in ("user", "user:", ":pass", ":"):
            old_argv = sys.argv
            sys.argv = ["http_server.py", "--auth", value]
            try:
                with self.assertRaises(SystemExit):
                    http_server._argparse()
            finally:
                sys.argv = old_argv

    def test_allow_delete_option(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--allow-delete"]
        try:
            args = http_server._argparse()
        finally:
            sys.argv = old_argv
        self.assertTrue(args.allow_delete)
        self.assertFalse(args.upload_only)

    def test_allow_delete_and_upload_only_are_mutually_exclusive(self):
        old_argv = sys.argv
        sys.argv = ["http_server.py", "--allow-delete", "--upload-only"]
        try:
            with self.assertRaises(SystemExit):
                http_server._argparse()
        finally:
            sys.argv = old_argv


class ConnectionHandlingTests(unittest.TestCase):
    def test_client_disconnect_does_not_escape_handler(self):
        handler = http_server.SimpleHTTPRequestHandler.__new__(
            http_server.SimpleHTTPRequestHandler
        )
        handler.close_connection = False

        original_handle = http_server.BaseHTTPRequestHandler.handle

        def raise_disconnect(_self):
            raise http_server.CONNECTION_ERRORS[0]()

        http_server.BaseHTTPRequestHandler.handle = raise_disconnect
        try:
            handler.handle()
        finally:
            http_server.BaseHTTPRequestHandler.handle = original_handle

        self.assertTrue(handler.close_connection)


class UploadLimitTests(unittest.TestCase):
    def test_upload_size_is_unlimited_by_default(self):
        handler = http_server.SimpleHTTPRequestHandler.__new__(
            http_server.SimpleHTTPRequestHandler
        )
        handler.headers = {'content-length': str(1024 * 1024 * 1024 * 10)}
        handler.max_upload_size = None

        self.assertFalse(handler.is_upload_too_large())

    def test_configured_large_upload_is_reported_as_too_large(self):
        handler = http_server.SimpleHTTPRequestHandler.__new__(
            http_server.SimpleHTTPRequestHandler
        )
        handler.headers = {'content-length': str((100 * http_server.BYTES_PER_MIB) + 1)}
        handler.max_upload_size = 100 * http_server.BYTES_PER_MIB

        self.assertTrue(handler.is_upload_too_large())


class QuietHandler(http_server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class HTTPRequestTestCase(unittest.TestCase):
    upload_only = False
    no_upload = False
    allow_delete = False
    auth_credentials = None

    def setUp(self):
        self.old_cwd = os.getcwd()
        self.temp_dir = tempfile.mkdtemp()
        os.chdir(self.temp_dir)
        with open("secret.txt", "w", encoding="utf-8") as secret:
            secret.write("secret")
        os.mkdir("secret-dir")

        handler_class = http_server.SimpleHTTPRequestHandler
        self.old_upload_only = handler_class.upload_only
        self.old_no_upload = handler_class.no_upload
        self.old_allow_delete = handler_class.allow_delete
        self.old_auth_credentials = handler_class.auth_credentials
        self.old_delete_token = handler_class.delete_token
        handler_class.upload_only = self.upload_only
        handler_class.no_upload = self.no_upload
        handler_class.allow_delete = self.allow_delete
        handler_class.auth_credentials = self.auth_credentials
        handler_class.delete_token = "test-delete-token"

        self.httpd = http_server.ThreadingHTTPServer(
            ("127.0.0.1", 0), QuietHandler
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever)
        self.thread.daemon = True
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
        handler_class = http_server.SimpleHTTPRequestHandler
        handler_class.upload_only = self.old_upload_only
        handler_class.no_upload = self.old_no_upload
        handler_class.allow_delete = self.old_allow_delete
        handler_class.auth_credentials = self.old_auth_credentials
        handler_class.delete_token = self.old_delete_token
        os.chdir(self.old_cwd)
        shutil.rmtree(self.temp_dir)

    def raw_request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def request(self, method, path, body=None, headers=None):
        status, _, response_body = self.raw_request(method, path, body=body, headers=headers)
        return status, response_body

    def post_file_raw(self, path, filename, content, headers=None):
        boundary = "test-boundary"
        body = (
            '--%s\r\n'
            'Content-Disposition: form-data; name="file"; filename="%s"\r\n'
            '\r\n' % (boundary, filename)
        ).encode("utf-8") + content + ("\r\n--%s--\r\n" % boundary).encode("utf-8")
        request_headers = {
            "Content-Type": "multipart/form-data; boundary=%s" % boundary,
        }
        request_headers.update(headers or {})
        return self.raw_request("POST", path, body=body, headers=request_headers)

    def post_file(self, path, filename, content, headers=None):
        status, _, response_body = self.post_file_raw(
            path, filename, content, headers=headers
        )
        return status, response_body

    def post_form_raw(self, path, fields, headers=None):
        request_headers = {"Content-Type": "application/x-www-form-urlencoded"}
        request_headers.update(headers or {})
        body = urlencode(fields).encode("utf-8")
        return self.raw_request("POST", path, body=body, headers=request_headers)

    def post_form(self, path, fields, headers=None):
        status, _, response_body = self.post_form_raw(path, fields, headers=headers)
        return status, response_body

    def follow_notice(self, response_headers, headers=None):
        location = response_headers.get("Location")
        self.assertTrue(location)
        return self.request("GET", location, headers=headers)

    def basic_auth_header(self, username, password):
        token = base64.b64encode(("%s:%s" % (username, password)).encode("utf-8")).decode("ascii")
        return {"Authorization": "Basic " + token}


class UploadOnlyModeTests(HTTPRequestTestCase):
    upload_only = True

    def test_directory_page_shows_upload_form_without_file_names(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertIn(b'ENCTYPE="multipart/form-data"', body)
        self.assertNotIn(b"secret.txt", body)
        self.assertNotIn(b"secret-dir", body)
        # Heading separator plus one below the upload form, no stray extra rule.
        self.assertEqual(body.count(b"<hr>"), 2)

    def test_existing_files_cannot_be_downloaded(self):
        status, body = self.request("GET", "/secret.txt")

        self.assertEqual(status, 404)
        self.assertNotIn(b"secret", body)

    def test_subdirectory_page_shows_upload_form_without_file_names(self):
        with open(os.path.join("secret-dir", "hidden.txt"), "w", encoding="utf-8") as hidden:
            hidden.write("hidden")

        status, body = self.request("GET", "/secret-dir/")

        self.assertEqual(status, 200)
        self.assertIn(b'ENCTYPE="multipart/form-data"', body)
        self.assertNotIn(b"hidden.txt", body)

    def test_uploads_are_still_accepted(self):
        status, response_headers, body = self.post_file_raw(
            "/", "uploaded.txt", b"uploaded content"
        )

        self.assertEqual(status, 303)
        self.assertEqual(body, b"")
        status, body = self.follow_notice(response_headers)

        self.assertEqual(status, 200)
        self.assertIn(b"upload success", body)
        self.assertIn(b'class="notice success"', body)
        with open("uploaded.txt", "rb") as uploaded:
            self.assertEqual(uploaded.read(), b"uploaded content")


class NoUploadModeTests(HTTPRequestTestCase):
    no_upload = True

    def test_directory_page_lists_files_without_upload_form(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertIn(b"secret.txt", body)
        self.assertIn(b"secret-dir/", body)
        self.assertNotIn(b'ENCTYPE="multipart/form-data"', body)
        self.assertEqual(body.count(b"<hr>"), 2)

    def test_existing_files_can_still_be_downloaded(self):
        status, body = self.request("GET", "/secret.txt")

        self.assertEqual(status, 200)
        self.assertEqual(body, b"secret")

    def test_uploads_are_rejected(self):
        status, _ = self.post_file("/", "uploaded.txt", b"uploaded content")

        self.assertEqual(status, 405)
        self.assertFalse(os.path.exists("uploaded.txt"))

    def test_upload_progress_ui_is_absent(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertNotIn(b'id="upload-progress"', body)
        self.assertNotIn(b"XMLHttpRequest", body)

    def test_subdirectory_listing_links_to_parent(self):
        status, body = self.request("GET", "/secret-dir/")

        self.assertEqual(status, 200)
        self.assertIn(b'<a href="../">../</a>', body)
        self.assertNotIn(b'ENCTYPE="multipart/form-data"', body)


class DefaultModeTests(HTTPRequestTestCase):
    def test_directory_page_lists_file_names(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertIn(b"secret.txt", body)
        self.assertIn(b"secret-dir/", body)
        self.assertIn(b'ENCTYPE="multipart/form-data"', body)
        self.assertIn(b"<style>", body)
        self.assertNotIn(b'<a href="../">../</a>', body)

    def test_subdirectory_listing_links_to_parent(self):
        status, body = self.request("GET", "/secret-dir/")

        self.assertEqual(status, 200)
        self.assertIn(b'<a href="../">../</a>', body)

    def test_existing_files_can_be_downloaded(self):
        status, body = self.request("GET", "/secret.txt")

        self.assertEqual(status, 200)
        self.assertEqual(body, b"secret")

    def test_upload_progress_ui_is_present(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertIn(b'class="upload-form"', body)
        self.assertIn(b'id="upload-progress"', body)
        self.assertIn(b'id="upload-status"', body)
        self.assertIn(b'id="upload-cancel"', body)
        self.assertIn(b"XMLHttpRequest", body)
        self.assertIn(b"FormData", body)
        self.assertIn(b"activeXhr.abort()", body)
        self.assertIn(b"Upload cancelled.", body)

    def test_failed_upload_shows_notice_on_directory_page(self):
        status, response_headers, body = self.raw_request(
            "POST",
            "/",
            body=b"not multipart",
            headers={"Content-Type": "text/plain"},
        )

        self.assertEqual(status, 303)
        self.assertEqual(body, b"")
        status, body = self.follow_notice(response_headers)

        self.assertEqual(status, 200)
        self.assertIn(b'class="notice failure"', body)
        self.assertIn(b"Content-Type must be multipart/form-data", body)

    def test_delete_form_is_absent_by_default(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertNotIn(b'class="delete-form"', body)
        self.assertNotIn(b"Delete</button>", body)

    def test_delete_form_post_is_rejected_by_default(self):
        status, _ = self.post_form(
            "/",
            {
                "action": "delete",
                "token": "test-delete-token",
                "filename": "secret.txt",
            },
        )

        self.assertEqual(status, 403)
        self.assertTrue(os.path.exists("secret.txt"))


class AuthTests(HTTPRequestTestCase):
    auth_credentials = ("alice", "secret")

    def test_requests_without_credentials_get_401(self):
        status, headers, body = self.raw_request("GET", "/")

        self.assertEqual(status, 401)
        self.assertEqual(headers.get("WWW-Authenticate"), 'Basic realm="simple_http_server"')
        self.assertNotIn(b"secret.txt", body)

    def test_head_without_credentials_gets_401(self):
        status, _, body = self.raw_request("HEAD", "/")

        self.assertEqual(status, 401)
        self.assertEqual(body, b"")

    def test_valid_credentials_allow_browsing_and_downloads(self):
        auth = self.basic_auth_header("alice", "secret")
        status, body = self.request("GET", "/", headers=auth)

        self.assertEqual(status, 200)
        self.assertIn(b"secret.txt", body)

        status, body = self.request("GET", "/secret.txt", headers=auth)

        self.assertEqual(status, 200)
        self.assertEqual(body, b"secret")

    def test_wrong_credentials_get_401(self):
        auth = self.basic_auth_header("alice", "wrong")
        status, _ = self.request("GET", "/", headers=auth)

        self.assertEqual(status, 401)

    def test_uploads_require_credentials(self):
        status, _ = self.post_file("/", "blocked.txt", b"blocked")

        self.assertEqual(status, 401)
        self.assertFalse(os.path.exists("blocked.txt"))

        auth = self.basic_auth_header("alice", "secret")
        status, response_headers, body = self.post_file_raw(
            "/", "allowed.txt", b"allowed", headers=auth
        )

        self.assertEqual(status, 303)
        self.assertEqual(body, b"")
        status, body = self.follow_notice(response_headers, headers=auth)

        self.assertEqual(status, 200)
        self.assertIn(b"upload success", body)
        self.assertIn(b'class="notice success"', body)
        self.assertTrue(os.path.exists("allowed.txt"))


class DeleteTests(HTTPRequestTestCase):
    allow_delete = True

    def delete(self, filename, token="test-delete-token", path="/"):
        status, response_headers, body = self.post_form_raw(
            path,
            {"action": "delete", "token": token, "filename": filename},
        )
        self.assertEqual(status, 303)
        self.assertEqual(body, b"")
        return self.follow_notice(response_headers)

    def test_delete_uses_redirect_and_notice(self):
        status, response_headers, body = self.post_form_raw(
            "/",
            {
                "action": "delete",
                "token": "test-delete-token",
                "filename": "secret.txt",
            },
        )

        self.assertEqual(status, 303)
        self.assertEqual(body, b"")
        self.assertIn("notice=", response_headers.get("Location"))
        status, page = self.follow_notice(response_headers)

        self.assertEqual(status, 200)
        self.assertIn(b'class="notice success"', page)
        self.assertNotIn(b"Delete Result Page", page)

    def test_listing_shows_delete_buttons_for_regular_files(self):
        status, body = self.request("GET", "/")

        self.assertEqual(status, 200)
        self.assertIn(b'class="delete-form"', body)
        self.assertIn(b'name="filename" value="secret.txt"', body)
        self.assertIn(b'name="token" value="test-delete-token"', body)
        self.assertNotIn(b'name="filename" value="secret-dir"', body)

    def test_delete_removes_file(self):
        status, body = self.delete("secret.txt")

        self.assertEqual(status, 200)
        self.assertIn(b"deleted", body)
        self.assertIn(b'class="notice success"', body)
        self.assertFalse(os.path.exists("secret.txt"))

    def test_delete_rejects_bad_token(self):
        status, body = self.delete("secret.txt", token="wrong-token")

        self.assertEqual(status, 200)
        self.assertIn(b'class="notice failure"', body)
        self.assertTrue(os.path.exists("secret.txt"))

    def test_delete_rejects_traversal_names(self):
        outside_name = os.path.basename(self.temp_dir) + "-outside.txt"
        outside_path = os.path.join(os.path.dirname(self.temp_dir), outside_name)
        with open(outside_path, "w", encoding="utf-8") as outside:
            outside.write("outside")
        try:
            status, body = self.delete("../" + outside_name)

            self.assertEqual(status, 200)
            self.assertIn(b'class="notice failure"', body)
            self.assertTrue(os.path.exists(outside_path))
        finally:
            os.remove(outside_path)

    def test_delete_rejects_directories(self):
        status, body = self.delete("secret-dir")

        self.assertEqual(status, 200)
        self.assertIn(b'class="notice failure"', body)
        self.assertTrue(os.path.isdir("secret-dir"))

    def test_delete_rejects_symlinks(self):
        try:
            os.symlink("secret.txt", "secret-link.txt")
        except (AttributeError, NotImplementedError, OSError):
            self.skipTest("symbolic links are not available")
        status, body = self.delete("secret-link.txt")

        self.assertEqual(status, 200)
        self.assertIn(b'class="notice failure"', body)
        self.assertTrue(os.path.islink("secret-link.txt"))
        self.assertTrue(os.path.exists("secret.txt"))

    def test_delete_rejects_unknown_files(self):
        status, body = self.delete("does-not-exist.txt")

        self.assertEqual(status, 200)
        self.assertIn(b'class="notice failure"', body)

    def test_delete_in_subdirectory(self):
        with open(os.path.join("secret-dir", "nested.txt"), "w", encoding="utf-8") as nested:
            nested.write("nested")

        status, body = self.delete("nested.txt", path="/secret-dir/")

        self.assertEqual(status, 200)
        self.assertIn(b"deleted", body)
        self.assertFalse(os.path.exists(os.path.join("secret-dir", "nested.txt")))


class DirectoryServingTests(HTTPRequestTestCase):
    def test_translate_path_uses_configured_root(self):
        old_root = http_server.SERVE_ROOT
        served_dir = tempfile.mkdtemp()
        try:
            http_server.SERVE_ROOT = served_dir
            translated = http_server.translate_path("/sub/file.txt")
            self.assertEqual(
                os.path.realpath(translated),
                os.path.realpath(os.path.join(served_dir, "sub", "file.txt")),
            )
            self.assertTrue(http_server.is_root_directory(served_dir))
            self.assertFalse(
                http_server.is_root_directory(os.path.join(served_dir, "sub"))
            )
        finally:
            http_server.SERVE_ROOT = old_root
            shutil.rmtree(served_dir)


class ConfiguredDirectoryServerTests(unittest.TestCase):
    def test_server_serves_directory_option_root(self):
        served_dir = tempfile.mkdtemp()
        other_dir = tempfile.mkdtemp()
        old_cwd = os.getcwd()
        old_root = http_server.SERVE_ROOT
        httpd = None
        thread = None
        try:
            with open(os.path.join(served_dir, "served.txt"), "w", encoding="utf-8") as served:
                served.write("served")
            with open(os.path.join(other_dir, "other.txt"), "w", encoding="utf-8") as other:
                other.write("other")
            os.chdir(other_dir)
            http_server.SERVE_ROOT = served_dir
            httpd = http_server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever)
            thread.daemon = True
            thread.start()

            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                connection.request("GET", "/")
                response = connection.getresponse()
                body = response.read()
            finally:
                connection.close()

            self.assertEqual(response.status, 200)
            self.assertIn(b"served.txt", body)
            self.assertNotIn(b"other.txt", body)
        finally:
            if httpd is not None:
                httpd.shutdown()
                httpd.server_close()
            if thread is not None:
                thread.join()
            http_server.SERVE_ROOT = old_root
            os.chdir(old_cwd)
            shutil.rmtree(served_dir)
            shutil.rmtree(other_dir)


class VersionTests(unittest.TestCase):
    def test_version_uses_x_x_format(self):
        self.assertRegex(http_server.__version__, r"^\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
