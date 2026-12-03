"""Windows Hello (UserConsentVerifier + IUserConsentVerifierInterop) + fallback availability checks.
Windows-only: on macOS/Linux every entry point reports 'unsupported' and callers
fall back to PIN authentication."""
import sys
import ctypes
from ctypes import wintypes
import uuid

IS_WINDOWS = sys.platform == "win32"
_HELLO_OK = None


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


IID_IUserConsentVerifierInterop = uuid.UUID("{39E050C3-4E74-441A-8DC0-B81104DF949C}")
IID_IAsyncOperation_UserConsentVerificationResult = uuid.UUID("{FD596FFD-2318-558F-9DBE-D21DF43764A5}")
IID_IAsyncInfo = uuid.UUID("{00000036-0000-0000-C000-000000000046}")

_guid_interop = GUID.from_buffer_copy(IID_IUserConsentVerifierInterop.bytes_le)
_guid_async_op = GUID.from_buffer_copy(IID_IAsyncOperation_UserConsentVerificationResult.bytes_le)
_guid_async_info = GUID.from_buffer_copy(IID_IAsyncInfo.bytes_le)


class InteropHelloOp:
    """Native Win32 interop wrapper for IUserConsentVerifierInterop.
    Ties the Windows Hello prompt directly to the caller's HWND so it never hides behind
    and automatically receives active keyboard focus."""

    def __init__(self, hwnd: int, message: str):
        self._async_ptr = ctypes.c_void_p()
        self._info_ptr = ctypes.c_void_p()
        combase = ctypes.WinDLL("combase", use_last_error=True)
        combase.RoInitialize(1)

        class_name = "Windows.Security.Credentials.UI.UserConsentVerifier"
        hstr_cls = ctypes.c_void_p()
        combase.WindowsCreateString(class_name, len(class_name), ctypes.byref(hstr_cls))

        interop_ptr = ctypes.c_void_p()
        hr = combase.RoGetActivationFactory(
            hstr_cls, ctypes.byref(_guid_interop), ctypes.byref(interop_ptr))
        combase.WindowsDeleteString(hstr_cls)
        if hr != 0 or not interop_ptr.value:
            raise RuntimeError(f"RoGetActivationFactory failed: {hex(hr)}")

        hstr_msg = ctypes.c_void_p()
        combase.WindowsCreateString(message, len(message), ctypes.byref(hstr_msg))

        vtbl = ctypes.cast(
            ctypes.cast(interop_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
            ctypes.POINTER(ctypes.c_void_p))
        fn = ctypes.WINFUNCTYPE(
            ctypes.HRESULT, ctypes.c_void_p, wintypes.HWND, ctypes.c_void_p,
            ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(vtbl[6])

        hr = fn(interop_ptr, wintypes.HWND(hwnd), hstr_msg,
                ctypes.byref(_guid_async_op), ctypes.byref(self._async_ptr))
        combase.WindowsDeleteString(hstr_msg)

        release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        release_fn(interop_ptr)

        if hr != 0 or not self._async_ptr.value:
            raise RuntimeError(f"RequestVerificationForWindowAsync failed: {hex(hr)}")

        # QI for IAsyncInfo
        async_vtbl = ctypes.cast(
            ctypes.cast(self._async_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
            ctypes.POINTER(ctypes.c_void_p))
        qi_fn = ctypes.WINFUNCTYPE(
            ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.c_void_p))(async_vtbl[0])
        qi_fn(self._async_ptr, ctypes.byref(_guid_async_info), ctypes.byref(self._info_ptr))

    def __del__(self):
        try:
            if getattr(self, "_info_ptr", None) and self._info_ptr.value:
                vtbl = ctypes.cast(
                    ctypes.cast(self._info_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
                    ctypes.POINTER(ctypes.c_void_p))
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])(self._info_ptr)
                self._info_ptr = ctypes.c_void_p()
            if getattr(self, "_async_ptr", None) and self._async_ptr.value:
                vtbl = ctypes.cast(
                    ctypes.cast(self._async_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
                    ctypes.POINTER(ctypes.c_void_p))
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])(self._async_ptr)
                self._async_ptr = ctypes.c_void_p()
        except Exception:
            pass

    @property
    def status(self) -> int:
        if not self._info_ptr.value:
            return 3  # Error
        info_vtbl = ctypes.cast(
            ctypes.cast(self._info_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
            ctypes.POINTER(ctypes.c_void_p))
        get_status_fn = ctypes.WINFUNCTYPE(
            ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))(info_vtbl[7])
        st = ctypes.c_uint32(0)
        get_status_fn(self._info_ptr, ctypes.byref(st))
        return st.value

    def get_results(self) -> int:
        if not self._async_ptr.value:
            return 6  # Canceled
        async_vtbl = ctypes.cast(
            ctypes.cast(self._async_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
            ctypes.POINTER(ctypes.c_void_p))
        get_results_fn = ctypes.WINFUNCTYPE(
            ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32))(async_vtbl[8])
        res = ctypes.c_int32(-1)
        hr = get_results_fn(self._async_ptr, ctypes.byref(res))
        return res.value if hr == 0 else -1

    def cancel(self):
        if self._info_ptr.value:
            info_vtbl = ctypes.cast(
                ctypes.cast(self._info_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
                ctypes.POINTER(ctypes.c_void_p))
            cancel_fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(info_vtbl[9])
            cancel_fn(self._info_ptr)


def _import_hello():
    try:
        from winsdk.windows.security.credentials.ui import (
            UserConsentVerifier,
            UserConsentVerificationResult,
            UserConsentVerifierAvailability,
        )
        from winsdk.windows.foundation import IAsyncOperation
        return UserConsentVerifier, UserConsentVerificationResult, UserConsentVerifierAvailability
    except Exception:
        return None, None, None


def _run_async(op):
    """Blocking wait on a winsdk IAsyncOperation (status: 0=Started,1=Completed,2=Canceled,3=Error)."""
    import time
    while getattr(op, "status", 1) == 0:
        time.sleep(0.02)
    if getattr(op, "status", 1) == 3:
        raise RuntimeError("async op failed")
    return op.get_results()


def hello_availability():
    """Returns 'available' | 'device_not_present' | 'not_configured_for_user' | 'unavailable' | 'unsupported'."""
    global _HELLO_OK
    if _HELLO_OK is not None:
        return _HELLO_OK
    if not IS_WINDOWS:
        _HELLO_OK = "unsupported"
        return _HELLO_OK
    UCV, _, UCVAvail = _import_hello()
    if UCV is None:
        _HELLO_OK = "unsupported"
        return _HELLO_OK
    try:
        avail = _run_async(UCV.check_availability_async())
        mapping = {
            getattr(UCVAvail, "AVAILABLE", 0): "available",
            getattr(UCVAvail, "DEVICE_NOT_PRESENT", 1): "device_not_present",
            getattr(UCVAvail, "NOT_CONFIGURED_FOR_USER", 2): "not_configured_for_user",
        }
        _HELLO_OK = mapping.get(avail, "unavailable")
    except Exception:
        _HELLO_OK = "unavailable"
    return _HELLO_OK


def verify_hello(message: str = "Authenticate to unlock DCC Authenticator") -> bool:
    """Blocking verify (legacy). Prefer request_verification + poll_verification."""
    UCV, UCVResult, _ = _import_hello()
    if UCV is None:
        return False
    try:
        result = _run_async(UCV.request_verification_async(message))
        return result == UCVResult.VERIFIED
    except Exception:
        return False


def request_verification(message: str, hwnd: int = 0):
    """Start Windows Hello prompt. Uses IUserConsentVerifierInterop with HWND when available
    so the prompt centers over the window and receives active focus naturally."""
    if not IS_WINDOWS:
        raise RuntimeError("Windows Hello unsupported on this platform")
    if hwnd:
        try:
            return InteropHelloOp(hwnd, message)
        except Exception:
            pass
    try:
        return InteropHelloOp(0, message)
    except Exception:
        pass
    UCV, _, _ = _import_hello()
    if UCV is None:
        raise RuntimeError("Windows Hello unsupported")
    return UCV.request_verification_async(message)


def poll_verification(op):
    """Returns None while pending, True/False when completed."""
    if isinstance(op, InteropHelloOp):
        st = op.status
        if st == 0:
            return None
        if st == 1:
            return op.get_results() == 0  # 0 = Verified
        return False
    _, UCVResult, _ = _import_hello()
    st = getattr(op, "status", 1)
    if st == 0:      # Started
        return None
    if st == 3:      # Error
        return False
    try:
        res = op.get_results()
    except Exception:
        return False
    return res == UCVResult.VERIFIED
