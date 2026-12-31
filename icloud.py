from contextlib import contextmanager

# CalDAV exposes DAVClient lazily at its package root. Import the module
# directly so the Windows bundler includes the actual implementation.
from caldav.davclient import DAVClient
from caldav.lib.error import AuthorizationError, DAVError, RateLimitError
from niquests.exceptions import RequestException, SSLError, Timeout


@contextmanager
def icloud_calendar(credentials, calendar_name):
    try:
        with DAVClient(url='https://caldav.icloud.com/', username=credentials[0],
                       password=credentials[1], timeout=15, enable_rfc6764=False) as client:
            calendars = [calendar for calendar in client.principal().get_calendars()
                         if calendar.name == calendar_name]
            if not calendars:
                raise ValueError(f'iCloud signed in, but could not find “{calendar_name}”. Create it in iCloud or change the name in Shift Sync Settings.')
            if len(calendars) != 1:
                raise ValueError(f'iCloud has more than one calendar named “{calendar_name}”. Give the calendar you want a unique name and update Settings.')
            yield calendars[0]
    except AuthorizationError as error:
        if error.status == 403:
            raise ValueError('Apple denied access to iCloud Calendar (403). Check that this Apple Account can use iCloud Calendar and that your app-specific password belongs to that account.') from None
        raise ValueError('Apple declined the iCloud sign-in. Check that the Apple Account email and app-specific password belong to the same account.') from None
    except RateLimitError:
        raise ValueError('iCloud Calendar is limiting requests. Wait a moment and try again.') from None
    except SSLError:
        raise ValueError('Windows could not establish a secure connection to iCloud Calendar. Check the PC clock and your network, then try again.') from None
    except (Timeout, TimeoutError):
        raise ValueError('iCloud Calendar took too long to respond. Try again in a moment.') from None
    except RequestException:
        raise ValueError('Shift Sync could not reach iCloud Calendar. Check your internet connection and try again.') from None
    except DAVError as error:
        status = f' (HTTP {error.status})' if isinstance(error.status, int) else ''
        raise ValueError(f'iCloud Calendar could not complete the request{status}. Try again in a moment.') from None
