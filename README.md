# simple_http_server

## Features

- ✔ simple
- ✔ upload
- ✔ batch upload
- ✔ download
- ✔ parent directory navigation
- ✔ clean basic styling
- ✔ upload-only mode
- ✔ no-upload (download-only) mode
- ✔ choose served directory
- ✔ optional HTTP Basic authentication
- ✔ optional file deletion
- ✔ upload progress bar
- ✔ cancel upload
- ✔ Python 3.9+
- ✔ Multi-threaded

## Usage

```bash
# get code
$ git clone https://github.com/vinaykatikireddy/http-server.git

# enter directory
$ cd http-server

# run server
$ python http_server.py 8000

# serve a specific directory instead of the current one
$ python http_server.py --directory /path/to/share 8000

# require HTTP Basic authentication
$ python http_server.py --auth user:password 8000

# allow deleting regular files from the listing
$ python http_server.py --allow-delete 8000

# optionally limit upload requests to 1 GiB
$ python http_server.py --max-upload-size 1024 8000

# show only the upload form and never list or serve existing files
$ python http_server.py --upload-only 8000

# disable uploads and only browse/download files
$ python http_server.py --no-upload 8000

# expose to another host in a trusted network
$ python http_server.py --bind 0.0.0.0 8000
```

## Security

This server is intended for temporary file sharing in trusted environments. The default bind address is `127.0.0.1`; use `--bind 0.0.0.0` only when you explicitly want other hosts to connect.

Uploaded file names are sanitized, and upload/delete notifications and directory listings escape user-controlled text. Upload size is unlimited by default; use `--max-upload-size MIB` to set a limit when you need one in trusted environments.

Use `--upload-only` (`-u`) to expose only the upload form: directory pages no longer list entries and existing files cannot be downloaded. Use `--no-upload` (`-n`) to disable uploads and only list/download files; POST requests receive `405 Method Not Allowed`. The two flags are mutually exclusive.

`--directory` (`-d`) serves an explicit directory instead of the current working directory. `--auth USER:PASSWORD` requires HTTP Basic authentication for every request. Basic authentication is sent as plaintext unless the connection is encrypted, so use it only on trusted networks or behind an HTTPS reverse proxy; there is no built-in TLS.

`--allow-delete` adds a Delete button with a confirmation prompt for regular files in directory listings. Deletion requires a random server-generated token, rejects path traversal, directories, and symbolic links, and is unavailable with `--upload-only`.

The upload form uses progressive-enhancement JavaScript to show upload progress and a Cancel button while an upload is running; cancelling aborts the request and the server removes any partial file. Without JavaScript it still submits as a normal multipart form. Upload and delete POSTs redirect back to the same directory page with a small success/failure notification banner instead of showing separate result pages.

## License

[MIT](https://tldrlegal.com/license/mit-license)
