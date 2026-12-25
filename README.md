# http-server

**A simple Python HTTP file server with uploads.**

`python -m http.server` can serve files for download — this one can receive them too.

Turn any folder into a temporary file-sharing page with batch uploads, upload progress, a cancel button, optional authentication, opt-in deletion, and an upload-only drop box mode. It supports Python 3.9+ and uses the maintained `python-multipart` parser for uploads.

## Quick start

```bash
git clone https://github.com/vinaykatikireddy/http-server.git
cd http-server
python -m pip install .
python http_server.py 8000
```

Open <http://127.0.0.1:8000> in your browser.

The port argument is optional and defaults to `8080`:

```bash
python http_server.py
```

Perfect for:

- Sending files from your phone to your laptop or PC over your local network
- Creating a temporary upload drop box on a trusted network
- Quickly sharing a folder without configuring a full file server
- Uploading or downloading files from a machine with only Python installed

## Features

- **Small, easy-to-install server** — Python 3.9+ with one focused multipart dependency
- **Uploads and batch uploads** — select one or multiple files from the browser
- **Upload progress and cancel** — cancel large accidental uploads; partial files are cleaned up
- **Works without JavaScript** — the upload form still submits normally; progress/cancel are progressive enhancements
- **Upload-only drop mode** — show only the upload form and never list or serve existing files
- **No-upload mode** — browse and download files only
- **Choose the served directory** — serve any folder with `--directory`
- **Optional HTTP Basic authentication** — protect every request with `--auth-user`
- **Opt-in file deletion** — add a Delete button with confirmation via `--allow-delete`
- **Upload size limit** — upload requests are capped at 5 GB by default; configure `--max-upload-size` to change the limit
- **Parent directory navigation** — browse nested folders with `../` links
- **Clean basic interface** — simple responsive styling with no external assets
- **Multi-threaded** — handles concurrent requests

## Why not `python -m http.server`?

| Feature | `python -m http.server` | http-server |
| --- | --- | --- |
| Download files | Yes | Yes |
| Upload files | No | Yes |
| Batch upload | No | Yes |
| Upload progress + cancel | No | Yes |
| Upload-only drop mode | No | Yes |
| Optional Basic auth | No | Yes |
| Delete files from the UI | No | Yes (opt-in) |
| Custom directory | Yes | Yes |

## Usage examples

```bash
# serve the current directory on port 8000
python http_server.py 8000

# serve a specific directory
python http_server.py --directory /path/to/share 8000

# require HTTP Basic authentication (prompts securely for the password)
python http_server.py --auth-user user 8000

# alternatively, supply the password through the environment
HTTP_SERVER_PASSWORD='your-password' python http_server.py --auth-user user 8000

# allow deleting regular files from the listing
python http_server.py --allow-delete 8000

# limit upload requests to 1 GiB
python http_server.py --max-upload-size 1024 8000

# show only the upload form and never list or serve existing files
python http_server.py --upload-only 8000

# disable uploads and only browse/download files
python http_server.py --no-upload 8000

# expose to another host on a trusted network
python http_server.py --bind 0.0.0.0 8000

# enable HTTPS using a certificate and private key
python http_server.py --tls-cert server.crt --tls-key server.key 8000

# limit each client IP to 120 requests per minute
python http_server.py --rate-limit 120 8000
```

## Options

| Option | Description |
| --- | --- |
| `port` | Port to listen on (default: `8080`) |
| `--bind`, `-b ADDRESS` | Bind address (default: `127.0.0.1`) |
| `--directory`, `-dir PATH` | Directory to serve (default: current working directory) |
| `--auth-user USER` | Require HTTP Basic authentication; password from `HTTP_SERVER_PASSWORD` or a secure prompt |
| `HTTP_SERVER_USERNAME` | Optional username environment variable when `--auth-user` is omitted |
| `HTTP_SERVER_PASSWORD` | Optional password environment variable; avoids prompting |
| `--allow-delete`, `-d` | Allow deleting regular files from directory listings |
| `--max-upload-size MIB` | Maximum upload request size in MiB (default: 5 GB) |
| `--rate-limit REQUESTS` | Maximum requests per client IP per minute (default: unlimited) |
| `--tls-cert PATH` | TLS certificate file (must be used with `--tls-key`) |
| `--tls-key PATH` | TLS private key file (must be used with `--tls-cert`) |
| `--upload-only`, `-u` | Show only the upload form; do not list or serve existing files |
| `--no-upload`, `-n` | Remove the upload form and reject uploads with `405` |
| `--version`, `-v` | Print the version and exit |

`--upload-only` and `--no-upload` are mutually exclusive. `--allow-delete` cannot be combined with `--upload-only`.

## Example workflow

1. Start the server on your computer:

   ```bash
   python http_server.py 8000
   ```

2. Find your computer's local IP address (for example `192.168.1.20`).
3. On your phone, open `http://192.168.1.20:8000/`.
4. Select one or more files and upload them.
5. Watch the progress bar, or hit **Cancel** if you picked the wrong file.

For a one-way drop box, start with `--upload-only` so visitors can upload but cannot browse or download existing files.

## Security

This server is intended for **temporary file sharing in trusted environments**. It is not a hardened public-internet service.

- The default bind address is `127.0.0.1`. Use `--bind 0.0.0.0` only when you explicitly want other hosts to connect.
- Basic authentication is sent as plaintext unless the connection is encrypted. Use `--tls-cert` and `--tls-key`, or an HTTPS reverse proxy, when authentication crosses an untrusted network.
- Upload requests are limited to 5 GB by default. Use `--max-upload-size MIB` to set a different limit.
- Uploaded file names are sanitized, and directory names, file names, upload/delete notifications, and paths are HTML-escaped.
- `--allow-delete` is opt-in, requires a random server-generated token, and only deletes regular non-symlink files inside the requested directory.
- `--upload-only` hides listings and blocks downloads, but anyone who can reach the server can still upload files.
- `--rate-limit REQUESTS` applies a per-client-IP request limit; it is disabled by default.

## Requirements

- Python 3.9 or newer
- `python-multipart` (installed automatically by `python -m pip install .`)

## License

[MIT](LICENSE)
