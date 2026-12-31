from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


def https_url(value):
    url = urlsplit(value)
    return url.scheme == 'https' and bool(url.hostname) and url.username is None and url.password is None


class CheckedRedirect(HTTPRedirectHandler):
    def __init__(self, permitted):
        self.permitted = permitted

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.permitted(newurl):
            raise HTTPError(req.full_url, code, 'Redirect destination is not allowed.', headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(request, permitted=https_url, *, timeout):
    url = request if isinstance(request, str) else request.full_url
    if not permitted(url):
        raise ValueError('The download destination is not allowed.')
    return build_opener(CheckedRedirect(permitted)).open(request, timeout=timeout)
