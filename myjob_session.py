def sign_in_required(previous, sign_in):
    if type(sign_in) is not bool:
        raise ValueError('Invalid MyJob session state.')
    return previous or sign_in


def session_message(sign_in):
    return ('MyJob needs a fresh sign-in. Open the MyJob pop-up to reconnect.' if sign_in else
            'MyJob could not refresh. Check the connection or open My Roster.')
