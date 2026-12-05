"""ctypes binding for preset_rs (ABI v12): CAN / CAN-FD / LIN / UDS device library.

Usage:
    import preset_rs as pr
    pr.load()                      # optional; first call loads automatically
    dev = pr.toomoss_open()
    ...
    pr.device_close(dev)
"""
import ctypes
import os
import platform
import sys
import warnings
from ctypes import (POINTER, Structure, byref, c_char_p, c_double, c_int32,
                    c_size_t, c_uint8, c_uint16, c_uint32, c_uint64, c_void_p)

PRESET_RS_ABI_VERSION = 12

PRESET_OK = 0
PRESET_ERR_NULL_PTR = -1
PRESET_ERR_BUFFER_TOO_SMALL = -2
PRESET_ERR_NOT_INIT = -3
PRESET_ERR_TIMEOUT = -4
PRESET_ERR_UDS_NEGATIVE = -5
PRESET_ERR_TRANSPORT = -6
PRESET_ERR_UNSUPPORTED = -7
PRESET_ERR_INVALID_ARG = -8
PRESET_ERR_BUSY = -9
PRESET_ERR_ISOTP = -10
PRESET_ERR_PANIC = -11
PRESET_ERR_CANCELLED = -12
PRESET_ERR_WAIT_TIMEOUT = -13
PRESET_ERR_NOT_READY = -14
PRESET_ERR_DIAGNOSTIC_OCCUPIED = -15

PRESET_CAP_TSMASTER = 1 << 9
PRESET_CAP_PCAN = 1 << 10
PRESET_CAP_VECTOR = 1 << 11
PRESET_CAP_AUTO_DRIVER = 1 << 20
PRESET_CAP_PCAN_LIN = 1 << 21
PRESET_CAP_TSMASTER_LIN = 1 << 22
PRESET_CAP_VECTOR_LIN = 1 << 23

PRESET_CAN_DIRECTION_TX = 0
PRESET_CAN_DIRECTION_RX = 1

PRESET_CAN_BACKEND_NONE = 0
PRESET_CAN_BACKEND_TOOMOSS = 1
PRESET_CAN_BACKEND_TSMASTER = 2
PRESET_CAN_BACKEND_PCAN = 3
PRESET_CAN_BACKEND_VECTOR = 4

PRESET_LOG_FILTER_OFF = 0
PRESET_LOG_FILTER_LIST = 1

PRESET_TOOMOSS_CHANNEL_1 = 1 << 0
PRESET_TOOMOSS_CHANNEL_2 = 1 << 1
PRESET_TOOMOSS_CHANNEL_3 = 1 << 2
PRESET_TOOMOSS_CHANNEL_4 = 1 << 3

PRESET_TOOMOSS_LIN_POWER_0V = 0
PRESET_TOOMOSS_LIN_POWER_12V = 1
PRESET_TOOMOSS_LIN_POWER_5V = 2

PRESET_TOOMOSS_ELINS_VER_IND83080 = 0
PRESET_TOOMOSS_ELINS_VER_IND83220 = 1
PRESET_TOOMOSS_ELINS_VER_IND83010 = 2

PRESET_TOOMOSS_MODEL_DEFAULT = 0
PRESET_TOOMOSS_MODEL_403 = 403
PRESET_TOOMOSS_MODEL_504 = 504
PRESET_TOOMOSS_MODEL_505 = 505

PRESET_LIN_PROTOCOL_13 = 0
PRESET_LIN_PROTOCOL_20 = 1
PRESET_LIN_PROTOCOL_21 = 2

PRESET_LIN_FUNCTIONAL_NAD = 0x7E
PRESET_LIN_BROADCAST_NAD = 0x7F

PRESET_VECTOR_HWTYPE_ANY = -1
PRESET_VECTOR_HWTYPE_NONE = 0
PRESET_VECTOR_HWTYPE_VIRTUAL = 1
PRESET_VECTOR_HWTYPE_CANCARDX = 2
PRESET_VECTOR_HWTYPE_CANAC2PCI = 6
PRESET_VECTOR_HWTYPE_CANCARDY = 12
PRESET_VECTOR_HWTYPE_CANCARDXL = 15
PRESET_VECTOR_HWTYPE_CANCASEXL = 21
PRESET_VECTOR_HWTYPE_CANCASEXL_LOG_OBSOLETE = 23
PRESET_VECTOR_HWTYPE_CANBOARDXL = 25
PRESET_VECTOR_HWTYPE_CANBOARDXL_PXI = 27
PRESET_VECTOR_HWTYPE_VN2600 = 29
PRESET_VECTOR_HWTYPE_VN2610 = 29
PRESET_VECTOR_HWTYPE_VN3300 = 37
PRESET_VECTOR_HWTYPE_VN3600 = 39
PRESET_VECTOR_HWTYPE_VN7600 = 41
PRESET_VECTOR_HWTYPE_CANCARDXLE = 43
PRESET_VECTOR_HWTYPE_VN8900 = 45
PRESET_VECTOR_HWTYPE_VN8950 = 47
PRESET_VECTOR_HWTYPE_VN2640 = 53
PRESET_VECTOR_HWTYPE_VN1610 = 55
PRESET_VECTOR_HWTYPE_VN1630 = 57
PRESET_VECTOR_HWTYPE_VN1640 = 59
PRESET_VECTOR_HWTYPE_VN8970 = 61
PRESET_VECTOR_HWTYPE_VN1611 = 63
PRESET_VECTOR_HWTYPE_VN5240 = 64
PRESET_VECTOR_HWTYPE_VN5610 = 65
PRESET_VECTOR_HWTYPE_VN5620 = 66
PRESET_VECTOR_HWTYPE_VN7570 = 67
PRESET_VECTOR_HWTYPE_VN5650 = 68
PRESET_VECTOR_HWTYPE_IPCLIENT = 69
PRESET_VECTOR_HWTYPE_IPSERVER = 71
PRESET_VECTOR_HWTYPE_VX1121 = 73
PRESET_VECTOR_HWTYPE_VX1131 = 75
PRESET_VECTOR_HWTYPE_VT6204 = 77
PRESET_VECTOR_HWTYPE_VN1630_LOG = 79
PRESET_VECTOR_HWTYPE_VN7610 = 81
PRESET_VECTOR_HWTYPE_VN7572 = 83
PRESET_VECTOR_HWTYPE_VN8972 = 85
PRESET_VECTOR_HWTYPE_VN0601 = 87
PRESET_VECTOR_HWTYPE_VN5640 = 89
PRESET_VECTOR_HWTYPE_VX0312 = 91
PRESET_VECTOR_HWTYPE_VH6501 = 94
PRESET_VECTOR_HWTYPE_VN8800 = 95
PRESET_VECTOR_HWTYPE_IPCL8800 = 96
PRESET_VECTOR_HWTYPE_IPSRV8800 = 97
PRESET_VECTOR_HWTYPE_CSMCAN = 98
PRESET_VECTOR_HWTYPE_VN5610A = 101
PRESET_VECTOR_HWTYPE_VN7640 = 102
PRESET_VECTOR_HWTYPE_VX1135 = 104
PRESET_VECTOR_HWTYPE_VN4610 = 105
PRESET_VECTOR_HWTYPE_VT6306 = 107
PRESET_VECTOR_HWTYPE_VT6104A = 108
PRESET_VECTOR_HWTYPE_VN5430 = 109
PRESET_VECTOR_HWTYPE_VTSSERVICE = 110
PRESET_VECTOR_HWTYPE_VN1530 = 112
PRESET_VECTOR_HWTYPE_VN1531 = 113
PRESET_VECTOR_HWTYPE_VX1161A = 114
PRESET_VECTOR_HWTYPE_VX1161B = 115

PRESET_TSMASTER_TSCAN_PRO = 1
PRESET_TSMASTER_TSCAN_LITE1 = 2
PRESET_TSMASTER_TC1001 = 3
PRESET_TSMASTER_TL1001 = 4
PRESET_TSMASTER_TC1011 = 5
PRESET_TSMASTER_TM5011 = 6
PRESET_TSMASTER_TC1002 = 7
PRESET_TSMASTER_TC1014 = 8
PRESET_TSMASTER_TSCANFD2517 = 9
PRESET_TSMASTER_TC1026 = 10
PRESET_TSMASTER_TC1016 = 11
PRESET_TSMASTER_TC1012 = 12
PRESET_TSMASTER_TC1013 = 13
PRESET_TSMASTER_TLOG1002 = 14
PRESET_TSMASTER_TC1034 = 15
PRESET_TSMASTER_TC1018 = 16
PRESET_TSMASTER_GW2116 = 17
PRESET_TSMASTER_TC2115 = 18
PRESET_TSMASTER_MP1013 = 19
PRESET_TSMASTER_TC1113 = 20
PRESET_TSMASTER_TC1114 = 21
PRESET_TSMASTER_TP1013 = 22
PRESET_TSMASTER_TC1017 = 23
PRESET_TSMASTER_TP1018 = 24
PRESET_TSMASTER_TF10XX = 25
PRESET_TSMASTER_TL1004_FD_4_LIN_2 = 26
PRESET_TSMASTER_TE1051 = 27
PRESET_TSMASTER_TP1051 = 28
PRESET_TSMASTER_TP1034 = 29
PRESET_TSMASTER_TTS9015 = 30
PRESET_TSMASTER_TP1026 = 31
PRESET_TSMASTER_TTS1026 = 32
PRESET_TSMASTER_TTS1034 = 33
PRESET_TSMASTER_TTS1018 = 34
PRESET_TSMASTER_TL1011 = 35
PRESET_TSMASTER_TTS1015_LIAUTO = 36
PRESET_TSMASTER_TTS1013_LIAUTO = 37
PRESET_TSMASTER_TTS1016PRO = 38
PRESET_TSMASTER_TC1054PRO = 39
PRESET_TSMASTER_TC1054 = 40
PRESET_TSMASTER_TLOG1038 = 41
PRESET_TSMASTER_TO1013 = 42
PRESET_TSMASTER_TC1034PRO = 43
PRESET_TSMASTER_TC1018PRO = 44
PRESET_TSMASTER_TC1038PRO = 45
PRESET_TSMASTER_TC1014PRO = 46
PRESET_TSMASTER_TC1034PROPLUS = 47
PRESET_TSMASTER_TA1038 = 48
PRESET_TSMASTER_TC1055PRO = 49
PRESET_TSMASTER_TC1056PRO = 50
PRESET_TSMASTER_TC1057PRO = 51
PRESET_TSMASTER_TC4016 = 52
PRESET_TSMASTER_GW2208 = 53
PRESET_TSMASTER_TLOG1039 = 54
PRESET_TSMASTER_GW1040 = 55
PRESET_TSMASTER_TC3014 = 56
PRESET_TSMASTER_TP1014 = 57
PRESET_TSMASTER_TA825_4 = 58
PRESET_TSMASTER_TC1013HV = 59
PRESET_TSMASTER_TC1052 = 60
PRESET_TSMASTER_TTS1017PRO = 61
PRESET_TSMASTER_TLOG1057 = 62
PRESET_TSMASTER_TC1017PRO = 63
PRESET_TSMASTER_GW2202 = 64
PRESET_TSMASTER_GW2204 = 65
PRESET_TSMASTER_GW2212 = 66
PRESET_TSMASTER_TA821 = 67
PRESET_TSMASTER_TX1000 = 68
PRESET_TSMASTER_TC1055PROPLUS = 69
PRESET_TSMASTER_TC1043 = 70

PRESET_RUNTIME_RUNNING = 0
PRESET_RUNTIME_RECOVERING = 1
PRESET_RUNTIME_STOPPING = 2
PRESET_RUNTIME_STOPPED = 3
PRESET_RUNTIME_FAULTED = 4

PRESET_REQUEST_ACCEPTED = 0
PRESET_REQUEST_TRANSMITTING = 1
PRESET_REQUEST_WAIT_RESPONSE = 2
PRESET_REQUEST_RECEIVING = 3
PRESET_REQUEST_RESPONSE_PENDING = 4
PRESET_REQUEST_CANCEL_REQUESTED = 5
PRESET_REQUEST_COMPLETED = 6
PRESET_REQUEST_CANCELLED = 7
PRESET_REQUEST_TIMED_OUT = 8
PRESET_REQUEST_FAILED = 9

PRESET_OUTCOME_NONE = 0
PRESET_OUTCOME_POSITIVE = 1
PRESET_OUTCOME_NEGATIVE = 2
PRESET_OUTCOME_SUPPRESSED_POSITIVE = 3
PRESET_OUTCOME_CANCELLED = 4
PRESET_OUTCOME_TIMEOUT = 5
PRESET_OUTCOME_ERROR = 6

PRESET_TIMEOUT_NONE = 0
PRESET_TIMEOUT_P2 = 1
PRESET_TIMEOUT_P2_STAR = 2
PRESET_TIMEOUT_TOTAL = 3
PRESET_TIMEOUT_N_BS = 4
PRESET_TIMEOUT_N_CR = 5

PRESET_ADDRESS_PHYSICAL = 0
PRESET_ADDRESS_FUNCTIONAL = 1

ERROR_NAMES = {v: k for k, v in globals().items() if k.startswith("PRESET_ERR_") or k == "PRESET_OK"}


# ---- Structs (natural alignment, same as the C header) ----

class PresetCanFdTiming(Structure):
    _fields_ = [
        ("nominal_brp", c_uint32),
        ("nominal_tseg1", c_uint32),
        ("nominal_tseg2", c_uint32),
        ("nominal_sjw", c_uint32),
        ("data_brp", c_uint32),
        ("data_tseg1", c_uint32),
        ("data_tseg2", c_uint32),
        ("data_sjw", c_uint32),
    ]


class PresetCanChannelConfig(Structure):
    _fields_ = [
        ("is_fd", c_uint8),
        ("brs", c_uint8),
        ("nominal_bitrate", c_uint32),
        ("data_bitrate", c_uint32),
        ("rx_buffer_size", c_uint32),
        ("poll_batch_size", c_uint32),
        ("min_tx_interval_us", c_uint32),
        ("min_rx_poll_interval_us", c_uint32),
    ]


class PresetAutoConfig(Structure):
    _fields_ = [
        ("channel", c_uint8),
        ("can", PresetCanChannelConfig),
        ("candidate_order", c_uint8 * 4),
    ]


class PresetToomossConfig(Structure):
    _fields_ = [
        ("channel", c_uint8),
        ("can", PresetCanChannelConfig),
    ]


class PresetToomossLinConfig(Structure):
    _fields_ = [
        ("channel", c_uint8),
        ("master_mode", c_uint8),
        ("baudrate", c_uint32),
    ]


class PresetToomossElinsConfig(Structure):
    _fields_ = [
        ("channels_mask", c_uint8),
        ("resistor_enabled", c_uint8),
        ("version", c_uint8),
        ("reserved", c_uint8),
        ("baudrate", c_uint32),
        ("receive_timeout_us", c_uint32),
    ]


class PresetPCANLinConfig(Structure):
    _fields_ = [
        ("channel", c_uint8),
        ("reserved", c_uint8),
        ("hardware_handle", c_uint16),
        ("baudrate", c_uint32),
    ]


class PresetTSMasterLinConfig(Structure):
    _fields_ = [
        ("application_channel", c_uint8),
        ("hardware_channel", c_uint8),
        ("protocol", c_uint8),
        ("reserved", c_uint8),
        ("hardware_index", c_int32),
        ("device_type", c_int32),
        ("baudrate", c_uint32),
    ]


class PresetVectorLinConfig(Structure):
    _fields_ = [
        ("application_channel", c_uint8),
        ("version", c_uint8),
        ("reserved", c_uint8 * 2),
        ("hardware_type", c_int32),
        ("hardware_index", c_uint32),
        ("hardware_channel", c_uint32),
        ("baudrate", c_uint32),
        ("rx_queue_size", c_uint32),
    ]


class PresetLinFrame(Structure):
    _fields_ = [
        ("frame_id", c_uint8),
        ("data_len", c_uint8),
        ("classic_checksum", c_uint8),
        ("checksum_known", c_uint8),
        ("data", c_uint8 * 8),
        ("timestamp", c_uint32),
        ("timestamp_us", c_uint64),
    ]

    @property
    def payload(self):
        return bytes(self.data[:min(self.data_len, 8)])


class PresetToomossElinsMessage(Structure):
    _fields_ = [
        ("data_len", c_uint8),
        ("break_bits", c_uint8),
        ("status", c_uint8),
        ("flags", c_uint8),
        ("sync", c_uint8),
        ("timestamp_high", c_uint8),
        ("msg_send_times", c_uint16),
        ("timestamp", c_uint32),
        ("cmd_code", c_uint8),
        ("device_id", c_uint8),
        ("register_address", c_uint16),
        ("crc16", c_uint16),
        ("data", c_uint8 * 64),
        ("ack_value", c_uint8 * 4),
    ]

    @property
    def payload(self):
        return bytes(self.data[:min(self.data_len, 64)])


class PresetPCANConfig(Structure):
    _fields_ = [
        ("channel", c_uint8),
        ("can", PresetCanChannelConfig),
    ]


class PresetTSMasterConfig(Structure):
    _fields_ = [
        ("application_channel", c_uint8),
        ("hardware_channel", c_uint8),
        ("hardware_index", c_int32),
        ("device_type", c_int32),
        ("can", PresetCanChannelConfig),
    ]


class PresetVectorConfig(Structure):
    _fields_ = [
        ("application_channel", c_uint8),
        ("hardware_type", c_int32),
        ("hardware_index", c_uint32),
        ("hardware_channel", c_uint32),
        ("nominal_sjw", c_uint32),
        ("nominal_tseg1", c_uint32),
        ("nominal_tseg2", c_uint32),
        ("data_sjw", c_uint32),
        ("data_tseg1", c_uint32),
        ("data_tseg2", c_uint32),
        ("driver_rx_queue_size", c_uint32),
        ("can", PresetCanChannelConfig),
    ]


class PresetCanFrameEx(Structure):
    _fields_ = [
        ("id", c_uint32),
        ("data_len", c_uint8),
        ("direction", c_uint8),
        ("is_fd", c_uint8),
        ("brs", c_uint8),
        ("is_extended", c_uint8),
        ("is_remote", c_uint8),
        ("esi", c_uint8),
        ("reserved", c_uint8),
        ("timestamp_us", c_uint64),
        ("data", c_uint8 * 64),
    ]

    @property
    def payload(self):
        if self.is_remote:
            return b""
        return bytes(self.data[:min(self.data_len, 64)])

    def __repr__(self):
        return "CanFrame(id=0x%X, len=%d, fd=%d, data=%s)" % (
            self.id, self.data_len, self.is_fd, self.payload.hex(" ").upper())


class PresetRxStats(Structure):
    _fields_ = [
        ("received", c_uint64),
        ("dropped", c_uint64),
        ("queued", c_uint32),
        ("capacity", c_uint32),
    ]


class PresetBusLoad(Structure):
    _fields_ = [
        ("load", c_double),
        ("window_ns", c_uint64),
        ("nominal_bitrate", c_uint32),
        ("data_bitrate", c_uint32),
        ("frame_count", c_uint64),
    ]


class PresetCanRuntimeOptions(Structure):
    _fields_ = [
        ("command_capacity", c_uint32),
        ("recovery_ms", c_uint32),
    ]


class PresetCanObserverOptions(Structure):
    _fields_ = [
        ("capacity", c_uint32),
        ("rx", c_uint8),
        ("tx", c_uint8),
    ]


class PresetRequestTimeouts(Structure):
    _fields_ = [
        ("p2_timeout_ms", c_uint32),
        ("p2_star_timeout_ms", c_uint32),
        ("total_timeout_ms", c_uint32),
    ]


class PresetCanDiagnosticConfig(Structure):
    _fields_ = [
        ("physical_id", c_uint32),
        ("response_id", c_uint32),
        ("functional_id", c_uint32),
        ("n_bs_ms", c_uint32),
        ("n_cr_ms", c_uint32),
        ("st_min_ms", c_uint32),
        ("max_pdu_len", c_uint32),
        ("tx_st_min_override_ms", c_uint32),
        ("addressing", c_uint8),
        ("padding_enabled", c_uint8),
        ("padding_byte", c_uint8),
        ("block_size", c_uint8),
        ("max_wait_frames", c_uint8),
        ("tx_st_min_override_enabled", c_uint8),
        ("manual_flow_control", c_uint8),
    ]


class PresetDiagnosticRequestInfo(Structure):
    _fields_ = [
        ("transaction_id", c_uint64),
        ("runtime_epoch", c_uint64),
        ("elapsed_us", c_uint64),
        ("response_len", c_uint64),
        ("state", c_uint32),
        ("outcome", c_uint32),
        ("error_code", c_int32),
        ("timeout_kind", c_uint32),
        ("pending_count", c_uint32),
        ("response_address", c_uint32),
        ("last_nrc", c_uint8),
    ]


class PresetCanCaptureEvent(Structure):
    _fields_ = [
        ("sequence", c_uint64),
        ("runtime_epoch", c_uint64),
        ("transaction_id", c_uint64),
        ("frame", PresetCanFrameEx),
    ]


class PresetCanRuntimeInfo(Structure):
    _fields_ = [
        ("runtime_epoch", c_uint64),
        ("transaction_id", c_uint64),
        ("recovery_remaining_us", c_uint64),
        ("state", c_uint32),
        ("physical_id", c_uint32),
        ("response_id", c_uint32),
        ("functional_id", c_uint32),
        ("call_in_progress", c_uint8),
    ]


STRUCTS = [
    PresetCanFdTiming, PresetCanChannelConfig, PresetAutoConfig, PresetToomossConfig,
    PresetToomossLinConfig, PresetToomossElinsConfig, PresetPCANLinConfig,
    PresetTSMasterLinConfig, PresetVectorLinConfig, PresetLinFrame,
    PresetToomossElinsMessage, PresetPCANConfig, PresetTSMasterConfig, PresetVectorConfig,
    PresetCanFrameEx, PresetRxStats, PresetBusLoad, PresetCanRuntimeOptions,
    PresetCanObserverOptions, PresetRequestTimeouts, PresetCanDiagnosticConfig,
    PresetDiagnosticRequestInfo, PresetCanCaptureEvent, PresetCanRuntimeInfo,
]


# ---- Opaque handles ----

class PresetDevice(Structure):
    pass


class PresetLinUdsClient(Structure):
    pass


class PresetCanRuntime(Structure):
    pass


class PresetCanObserver(Structure):
    pass


class PresetCanPeriodic(Structure):
    pass


class PresetDiagnosticRequest(Structure):
    pass


DevicePtr = POINTER(PresetDevice)
LinUdsClientPtr = POINTER(PresetLinUdsClient)
RuntimePtr = POINTER(PresetCanRuntime)
ObserverPtr = POINTER(PresetCanObserver)
PeriodicPtr = POINTER(PresetCanPeriodic)
RequestPtr = POINTER(PresetDiagnosticRequest)

u8p = POINTER(c_uint8)
sizep = POINTER(c_size_t)


# ---- Errors ----

class PresetError(Exception):
    def __init__(self, code, message="", func=""):
        self.code = code
        self.name = ERROR_NAMES.get(code, "PRESET_ERR_UNKNOWN")
        self.message = message
        self.func = func
        text = "%s failed: %s (%d)" % (func or "preset_rs", self.name, code)
        if message:
            text += ": " + message
        super().__init__(text)


# ---- Function table: name -> (restype, argtypes, status_checked) ----
# status_checked=True: int32 status; negative codes raise PresetError.

_S = c_int32
_FUNCS = {
    "preset_version": (c_char_p, [], False),
    "preset_abi_version": (c_uint32, [], False),
    "preset_get_capabilities": (c_uint64, [], False),
    "preset_auto_default_config": (PresetAutoConfig, [], False),
    "preset_pcan_default_fd_timing": (PresetCanFdTiming, [], False),
    "preset_toomoss_default_fd_timing": (PresetCanFdTiming, [], False),
    "preset_toomoss_default_config": (PresetToomossConfig, [], False),
    "preset_toomoss_lin_default_config": (PresetToomossLinConfig, [], False),
    "preset_toomoss_elins_default_config": (PresetToomossElinsConfig, [], False),
    "preset_pcan_default_config": (PresetPCANConfig, [], False),
    "preset_tsmaster_default_config": (PresetTSMasterConfig, [], False),
    "preset_vector_default_config": (PresetVectorConfig, [], False),
    "preset_pcan_lin_default_config": (PresetPCANLinConfig, [], False),
    "preset_tsmaster_lin_default_config": (PresetTSMasterLinConfig, [], False),
    "preset_vector_lin_default_config": (PresetVectorLinConfig, [], False),

    "preset_log_init": (_S, [c_char_p], True),
    "preset_log_shutdown": (None, [], False),
    "preset_set_print_log": (None, [c_uint8], False),
    "preset_log_dropped_count": (c_uint64, [], False),
    "preset_set_log_filter": (_S, [c_uint8, POINTER(c_uint32), c_size_t], True),

    "preset_auto_open": (_S, [POINTER(PresetAutoConfig), POINTER(DevicePtr)], True),
    "preset_device_get_backend": (_S, [DevicePtr, u8p], True),
    "preset_toomoss_open": (_S, [POINTER(DevicePtr)], True),
    "preset_toomoss_can_init": (_S, [DevicePtr, POINTER(PresetToomossConfig), POINTER(PresetCanFdTiming)], True),
    "preset_toomoss_lin_init": (_S, [DevicePtr, POINTER(PresetToomossLinConfig)], True),
    "preset_toomoss_lin_try_read": (_S, [DevicePtr, c_uint8, POINTER(PresetLinFrame), sizep], True),
    "preset_toomoss_lin_break": (_S, [DevicePtr, c_uint8], True),
    "preset_toomoss_lin_set_power": (_S, [DevicePtr, c_uint8, c_uint8], True),
    "preset_toomoss_elins_init": (_S, [DevicePtr, POINTER(PresetToomossElinsConfig)], True),
    "preset_toomoss_elins_read": (_S, [DevicePtr, c_uint8, POINTER(PresetToomossElinsMessage), sizep], True),

    "preset_pcan_lin_init": (_S, [DevicePtr, POINTER(PresetPCANLinConfig)], True),
    "preset_tsmaster_lin_init": (_S, [DevicePtr, POINTER(PresetTSMasterLinConfig)], True),
    "preset_vector_lin_init": (_S, [DevicePtr, POINTER(PresetVectorLinConfig)], True),
    "preset_pcan_lin_init_slave": (_S, [DevicePtr, POINTER(PresetPCANLinConfig)], True),
    "preset_tsmaster_lin_init_slave": (_S, [DevicePtr, POINTER(PresetTSMasterLinConfig)], True),
    "preset_vector_lin_init_slave": (_S, [DevicePtr, POINTER(PresetVectorLinConfig)], True),

    "preset_lin_slave_set_response": (_S, [DevicePtr, c_uint8, c_uint8, u8p, c_size_t, c_uint8, c_uint8], True),
    "preset_lin_slave_clear_response": (_S, [DevicePtr, c_uint8, c_uint8], True),
    "preset_lin_wakeup": (_S, [DevicePtr, c_uint8], True),
    "preset_lin_master_write": (_S, [DevicePtr, c_uint8, c_uint8, u8p, c_size_t], True),
    "preset_lin_master_read": (_S, [DevicePtr, c_uint8, c_uint8, c_uint32, POINTER(PresetLinFrame)], True),
    "preset_lin_uds_client_new": (_S, [DevicePtr, c_uint8, c_uint8, POINTER(LinUdsClientPtr)], True),
    "preset_lin_uds_set_poll_interval": (_S, [LinUdsClientPtr, c_uint32], True),
    "preset_lin_uds_client_close": (_S, [POINTER(LinUdsClientPtr)], True),

    "preset_pcan_open": (_S, [POINTER(DevicePtr)], True),
    "preset_pcan_can_init": (_S, [DevicePtr, POINTER(PresetPCANConfig), POINTER(PresetCanFdTiming)], True),
    "preset_tsmaster_open": (_S, [POINTER(DevicePtr)], True),
    "preset_tsmaster_can_init": (_S, [DevicePtr, POINTER(PresetTSMasterConfig)], True),
    "preset_vector_open": (_S, [POINTER(DevicePtr)], True),
    "preset_vector_can_init": (_S, [DevicePtr, POINTER(PresetVectorConfig)], True),

    "preset_can_write_with_brs": (_S, [DevicePtr, c_uint8, c_uint32, c_uint8, c_uint8, u8p, c_size_t], True),
    "preset_can_write_ex": (_S, [DevicePtr, c_uint8, POINTER(PresetCanFrameEx)], True),
    "preset_can_try_read_ex": (_S, [DevicePtr, c_uint8, POINTER(PresetCanFrameEx), sizep], True),
    "preset_device_close": (_S, [POINTER(DevicePtr)], True),
    "preset_last_error": (_S, [u8p, c_size_t, sizep], False),

    "preset_can_runtime_new": (_S, [DevicePtr, c_uint8, POINTER(PresetCanRuntimeOptions), POINTER(RuntimePtr)], True),
    "preset_can_runtime_get_info": (_S, [RuntimePtr, POINTER(PresetCanRuntimeInfo)], True),
    "preset_can_runtime_copy_error": (_S, [RuntimePtr, u8p, c_size_t, sizep], False),
    "preset_can_runtime_write_with_brs": (_S, [RuntimePtr, c_uint32, c_uint8, c_uint8, u8p, c_size_t], True),
    "preset_can_runtime_write_ex": (_S, [RuntimePtr, POINTER(PresetCanFrameEx)], True),
    "preset_can_runtime_get_bus_load": (_S, [RuntimePtr, POINTER(PresetBusLoad)], True),
    "preset_can_observer_new": (_S, [RuntimePtr, POINTER(PresetCanObserverOptions), POINTER(ObserverPtr)], True),
    "preset_can_observer_try_read": (_S, [ObserverPtr, POINTER(PresetCanCaptureEvent), c_size_t, sizep], True),
    "preset_can_observer_get_stats": (_S, [ObserverPtr, POINTER(PresetRxStats)], True),
    "preset_can_observer_close": (_S, [POINTER(ObserverPtr)], True),
    "preset_can_periodic_start": (_S, [RuntimePtr, POINTER(PresetCanFrameEx), c_size_t, c_uint32, POINTER(PeriodicPtr)], True),
    "preset_can_periodic_cancel": (_S, [PeriodicPtr], True),
    "preset_can_periodic_close": (_S, [POINTER(PeriodicPtr)], True),
    "preset_can_request_start": (_S, [RuntimePtr, POINTER(PresetCanDiagnosticConfig), POINTER(PresetRequestTimeouts),
                                      u8p, c_size_t, POINTER(RequestPtr)], True),
    "preset_lin_request_start": (_S, [LinUdsClientPtr, POINTER(PresetRequestTimeouts), u8p, c_size_t,
                                      POINTER(RequestPtr)], True),
    "preset_request_get_info": (_S, [RequestPtr, POINTER(PresetDiagnosticRequestInfo)], True),
    "preset_request_cancel": (_S, [RequestPtr], True),
    "preset_request_wait": (_S, [RequestPtr, c_uint32], False),
    "preset_request_copy_response": (_S, [RequestPtr, u8p, c_size_t, sizep], False),
    "preset_request_copy_error": (_S, [RequestPtr, u8p, c_size_t, sizep], False),
    "preset_request_close": (_S, [POINTER(RequestPtr)], True),
    "preset_can_runtime_stop": (_S, [RuntimePtr], True),
    "preset_can_runtime_wait_stopped": (_S, [RuntimePtr, c_uint32], False),
    "preset_can_runtime_close": (_S, [POINTER(RuntimePtr)], True),
    "preset_lin_uds_set_recovery_interval": (_S, [LinUdsClientPtr, c_uint32], True),
    "preset_lin_uds_wait_idle": (_S, [LinUdsClientPtr, c_uint32], False),
}

# Optional ABI v12 extensions (present in newer preset_rs builds).
_OPTIONAL_FUNCS = {
    "preset_toomoss_default_fd_timing_for_model": (_S, [c_uint16, POINTER(PresetCanFdTiming)], True),
    "preset_toomoss_set_device_model": (_S, [DevicePtr, c_uint16], True),
    "preset_toomoss_get_device_model": (_S, [DevicePtr, POINTER(c_uint16)], True),
}


# ---- Loading ----

_lib = None
_loaded_path = None
_dll_dir_handles = []


def _lib_name():
    if sys.platform == "win32":
        return "preset_rs.dll"
    if sys.platform == "darwin":
        return "libpreset_rs.dylib"
    return "libpreset_rs.so"


def _platform_dist_subdir():
    return "%s-%s" % (platform.system().lower(), platform.machine().lower())


def _resolve_candidate(path, name):
    expanded = os.path.expanduser(path)
    if os.path.isdir(expanded):
        direct = os.path.join(expanded, name)
        if os.path.isfile(direct):
            return direct
        for sub in (
            os.path.join(expanded, "dist", _platform_dist_subdir(), name),
            os.path.join(expanded, "target", "release", name),
        ):
            if os.path.isfile(sub):
                return sub
        return direct
    return expanded


def _candidate_paths():
    name = _lib_name()
    env = os.environ.get("PRESET_RS_DLL", "").strip()
    if env:
        return [_resolve_candidate(env, name)]
    here = os.path.dirname(os.path.abspath(__file__))
    pkg_root = os.path.abspath(os.path.join(here, ".."))
    repo_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
    sibling_repo = os.path.abspath(os.path.join(repo_root, "..", "preset_rs"))
    candidates = [
        os.path.join(os.getcwd(), name),
        os.path.join(here, "bin", name),
        os.path.join(here, name),
        os.path.join(pkg_root, name),
        os.path.join(repo_root, name),
        os.path.join(sibling_repo, "dist", _platform_dist_subdir(), name),
        os.path.join(sibling_repo, "target", "release", name),
        name,
    ]
    unique = []
    seen = set()
    for p in candidates:
        key = os.path.normcase(os.path.abspath(p)) if os.path.dirname(p) else p
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _errcheck(result, func, args):
    if result < 0:
        raise PresetError(result, last_error(), func.__name__)
    return result


def load(path=None):
    """Load the library (path, else $PRESET_RS_DLL, else MCP root / cwd / package dir / PATH)."""
    global _lib, _loaded_path
    name = _lib_name()
    paths = [_resolve_candidate(path, name)] if path else _candidate_paths()
    errors = []
    lib = None
    loaded_from = None
    for p in paths:
        is_file = os.path.isfile(p)
        if not is_file and os.path.dirname(p):
            errors.append("%s: not found" % p)
            continue
        target = os.path.abspath(p) if is_file else p
        if is_file and sys.platform == "win32":
            dll_dir = os.path.dirname(target)
            if hasattr(os, "add_dll_directory"):
                _dll_dir_handles.append(os.add_dll_directory(dll_dir))
            path_entries = [os.path.normcase(e) for e in os.environ.get("PATH", "").split(os.pathsep) if e]
            if os.path.normcase(dll_dir) not in path_entries:
                os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")
        try:
            lib = ctypes.CDLL(target)
            loaded_from = target
            break
        except OSError as e:
            errors.append("%s: %s" % (p, e))
    if lib is None:
        raise OSError("cannot load preset_rs library (64/32-bit must match Python):\n  " + "\n  ".join(errors))

    for name, (restype, argtypes, checked) in _FUNCS.items():
        fn = getattr(lib, name)
        fn.restype = restype
        fn.argtypes = argtypes
        if checked:
            fn.errcheck = _errcheck
    for name, (restype, argtypes, checked) in _OPTIONAL_FUNCS.items():
        fn = getattr(lib, name, None)
        if fn is None:
            continue
        fn.restype = restype
        fn.argtypes = argtypes
        if checked:
            fn.errcheck = _errcheck
    _lib = lib
    _loaded_path = loaded_from

    abi = lib.preset_abi_version()
    if abi != PRESET_RS_ABI_VERSION:
        _lib = None
        _loaded_path = None
        raise RuntimeError("preset_rs ABI mismatch: DLL reports %d, binding expects %d" % (abi, PRESET_RS_ABI_VERSION))
    return lib


def lib():
    """Raw ctypes library with all prototypes set; loads on first use."""
    return _lib or load()


def _require_symbol(name):
    fn = getattr(lib(), name, None)
    if fn is None:
        raise RuntimeError(
            "loaded preset_rs library does not export %s; update preset_rs.dll to a build with Toomoss model support"
            % name
        )
    return fn


# ---- Buffer helpers ----

def _u8buf(data):
    data = bytes(data)
    return (c_uint8 * max(len(data), 1)).from_buffer_copy(data or b"\0"), len(data)


def _copy_bytes(fn, *handle):
    """Two-call pattern: query length with NULL/0, then copy. Returns (rc, bytes)."""
    n = c_size_t(0)
    rc = fn(*handle, None, 0, byref(n))
    if rc < 0 and rc != PRESET_ERR_BUFFER_TOO_SMALL:
        return rc, b""
    if n.value == 0:
        return rc, b""
    buf = (c_uint8 * n.value)()
    rc = fn(*handle, buf, n.value, byref(n))
    return rc, bytes(buf[:n.value])


def last_error():
    """Latest synchronous error text on this thread ('' if none)."""
    if _lib is None:
        return ""
    rc, data = _copy_bytes(_lib.preset_last_error)
    return data.decode("utf-8", "replace") if rc >= 0 else ""


# ---- Info / logging ----

def version():
    return lib().preset_version().decode("utf-8", "replace")


def abi_version():
    return lib().preset_abi_version()


def capabilities():
    return lib().preset_get_capabilities()


def capability_names(caps=None):
    caps = capabilities() if caps is None else caps
    return [k for k, v in globals().items() if k.startswith("PRESET_CAP_") and caps & v]


def log_init(name="preset"):
    lib().preset_log_init(name.encode("utf-8"))


def log_shutdown():
    lib().preset_log_shutdown()


def set_print_log(enable=True):
    lib().preset_set_print_log(1 if enable else 0)


def log_dropped_count():
    return lib().preset_log_dropped_count()


def set_log_filter(ids=None):
    """ids=None -> filter OFF; a list (possibly empty) -> LIST mode with those 11-bit IDs."""
    if ids is None:
        lib().preset_set_log_filter(PRESET_LOG_FILTER_OFF, None, 0)
        return
    arr = (c_uint32 * max(len(ids), 1))(*ids)
    lib().preset_set_log_filter(PRESET_LOG_FILTER_LIST, arr, len(ids))


# ---- Default configs (struct returned by value) ----

def auto_default_config(): return lib().preset_auto_default_config()
def pcan_default_fd_timing(): return lib().preset_pcan_default_fd_timing()
def toomoss_default_fd_timing(): return lib().preset_toomoss_default_fd_timing()
def toomoss_default_fd_timing_for_model(model=PRESET_TOOMOSS_MODEL_DEFAULT):
    timing = PresetCanFdTiming()
    _require_symbol("preset_toomoss_default_fd_timing_for_model")(model, byref(timing))
    return timing
def toomoss_default_config(): return lib().preset_toomoss_default_config()
def toomoss_lin_default_config(): return lib().preset_toomoss_lin_default_config()
def toomoss_elins_default_config(): return lib().preset_toomoss_elins_default_config()
def pcan_default_config(): return lib().preset_pcan_default_config()
def tsmaster_default_config(): return lib().preset_tsmaster_default_config()
def vector_default_config(): return lib().preset_vector_default_config()
def pcan_lin_default_config(): return lib().preset_pcan_lin_default_config()
def tsmaster_lin_default_config(): return lib().preset_tsmaster_lin_default_config()
def vector_lin_default_config(): return lib().preset_vector_lin_default_config()


# ---- Devices ----

def _open(fn, *args):
    dev = DevicePtr()
    fn(*args, byref(dev))
    return dev


def auto_open(config=None):
    return _open(lib().preset_auto_open, byref(config or auto_default_config()))


def toomoss_open():
    return _open(lib().preset_toomoss_open)


def toomoss_set_device_model(dev, model):
    _require_symbol("preset_toomoss_set_device_model")(dev, model)


def toomoss_get_device_model(dev):
    out = c_uint16()
    _require_symbol("preset_toomoss_get_device_model")(dev, byref(out))
    return out.value


def pcan_open():
    return _open(lib().preset_pcan_open)


def tsmaster_open():
    return _open(lib().preset_tsmaster_open)


def vector_open():
    return _open(lib().preset_vector_open)


def device_get_backend(dev):
    out = c_uint8()
    lib().preset_device_get_backend(dev, byref(out))
    return out.value


def device_close(dev):
    """Clears dev on success. Raises PresetError(BUSY) while a runtime/LIN client is alive."""
    if dev:
        lib().preset_device_close(byref(dev))


def _opt(timing):
    return byref(timing) if timing is not None else None


def toomoss_can_init(dev, config, timing=None):
    lib().preset_toomoss_can_init(dev, byref(config), _opt(timing))


def pcan_can_init(dev, config, timing=None):
    lib().preset_pcan_can_init(dev, byref(config), _opt(timing))


def tsmaster_can_init(dev, config):
    lib().preset_tsmaster_can_init(dev, byref(config))


def vector_can_init(dev, config):
    lib().preset_vector_can_init(dev, byref(config))


# ---- Raw CAN ----

def can_write(dev, channel, can_id, data, is_fd=False, brs=False):
    buf, n = _u8buf(data)
    lib().preset_can_write_with_brs(dev, channel, can_id, int(bool(is_fd)), int(bool(brs)), buf, n)


def make_can_frame(can_id, data=b"", is_fd=False, brs=False, is_extended=False, is_remote=False, dlc=None):
    f = PresetCanFrameEx()
    f.id = can_id
    f.direction = PRESET_CAN_DIRECTION_TX
    f.is_fd, f.brs = int(bool(is_fd)), int(bool(brs))
    f.is_extended, f.is_remote = int(bool(is_extended)), int(bool(is_remote))
    data = bytes(data)
    ctypes.memmove(f.data, data, min(len(data), 64))
    f.data_len = dlc if dlc is not None else len(data)
    return f


def can_write_ex(dev, channel, frame):
    lib().preset_can_write_ex(dev, channel, byref(frame))


def can_try_read_ex(dev, channel, max_frames=256):
    arr = (PresetCanFrameEx * max_frames)()
    n = c_size_t(max_frames)
    lib().preset_can_try_read_ex(dev, channel, arr, byref(n))
    return list(arr[:n.value])


# ---- LIN ----

def toomoss_lin_init(dev, config):
    lib().preset_toomoss_lin_init(dev, byref(config))


def toomoss_lin_try_read(dev, channel, max_frames=64):
    arr = (PresetLinFrame * max_frames)()
    n = c_size_t(max_frames)
    lib().preset_toomoss_lin_try_read(dev, channel, arr, byref(n))
    return list(arr[:n.value])


def toomoss_lin_break(dev, channel):
    lib().preset_toomoss_lin_break(dev, channel)


def toomoss_lin_set_power(dev, channel, voltage):
    lib().preset_toomoss_lin_set_power(dev, channel, voltage)


def toomoss_elins_init(dev, config):
    lib().preset_toomoss_elins_init(dev, byref(config))


def toomoss_elins_read(dev, channel, max_messages=64):
    arr = (PresetToomossElinsMessage * max_messages)()
    n = c_size_t(max_messages)
    lib().preset_toomoss_elins_read(dev, channel, arr, byref(n))
    return list(arr[:n.value])


def pcan_lin_init(dev, config, slave=False):
    (lib().preset_pcan_lin_init_slave if slave else lib().preset_pcan_lin_init)(dev, byref(config))


def tsmaster_lin_init(dev, config, slave=False):
    (lib().preset_tsmaster_lin_init_slave if slave else lib().preset_tsmaster_lin_init)(dev, byref(config))


def vector_lin_init(dev, config, slave=False):
    (lib().preset_vector_lin_init_slave if slave else lib().preset_vector_lin_init)(dev, byref(config))


def lin_slave_set_response(dev, channel, frame_id, data, classic_checksum=False, single_shot=False):
    buf, n = _u8buf(data)
    lib().preset_lin_slave_set_response(dev, channel, frame_id, buf, n,
                                        int(bool(classic_checksum)), int(bool(single_shot)))


def lin_slave_clear_response(dev, channel, frame_id):
    lib().preset_lin_slave_clear_response(dev, channel, frame_id)


def lin_wakeup(dev, channel):
    lib().preset_lin_wakeup(dev, channel)


def lin_master_write(dev, channel, frame_id, data):
    buf, n = _u8buf(data)
    lib().preset_lin_master_write(dev, channel, frame_id, buf, n)


def lin_master_read(dev, channel, frame_id, timeout_ms=100):
    """Returns a PresetLinFrame; raises PresetError(PRESET_ERR_TIMEOUT) when no slave answers."""
    frame = PresetLinFrame()
    lib().preset_lin_master_read(dev, channel, frame_id, timeout_ms, byref(frame))
    return frame


def lin_uds_client_new(dev, channel, nad):
    client = LinUdsClientPtr()
    lib().preset_lin_uds_client_new(dev, channel, nad, byref(client))
    return client


def lin_uds_set_poll_interval(client, interval_ms):
    lib().preset_lin_uds_set_poll_interval(client, interval_ms)


def lin_uds_set_recovery_interval(client, recovery_ms):
    lib().preset_lin_uds_set_recovery_interval(client, recovery_ms)


def lin_uds_wait_idle(client, wait_timeout_ms):
    """Returns True when idle, False on PRESET_ERR_WAIT_TIMEOUT."""
    return _wait_result(lib().preset_lin_uds_wait_idle(client, wait_timeout_ms), "preset_lin_uds_wait_idle")


def lin_uds_client_close(client):
    if client:
        lib().preset_lin_uds_client_close(byref(client))


# ---- CAN runtime / observer ----

def runtime_options(command_capacity=256, recovery_ms=100):
    return PresetCanRuntimeOptions(command_capacity, recovery_ms)


def can_runtime_new(dev, channel, options=None):
    rt = RuntimePtr()
    lib().preset_can_runtime_new(dev, channel, byref(options or runtime_options()), byref(rt))
    return rt


def can_runtime_get_info(rt):
    info = PresetCanRuntimeInfo()
    lib().preset_can_runtime_get_info(rt, byref(info))
    return info


def can_runtime_copy_error(rt):
    rc, data = _copy_bytes(lib().preset_can_runtime_copy_error, rt)
    return data.decode("utf-8", "replace")


def can_runtime_write(rt, can_id, data, is_fd=False, brs=False):
    buf, n = _u8buf(data)
    lib().preset_can_runtime_write_with_brs(rt, can_id, int(bool(is_fd)), int(bool(brs)), buf, n)


def can_runtime_write_ex(rt, frame):
    lib().preset_can_runtime_write_ex(rt, byref(frame))


def can_runtime_get_bus_load(rt):
    load_ = PresetBusLoad()
    lib().preset_can_runtime_get_bus_load(rt, byref(load_))
    return load_


def can_runtime_stop(rt):
    lib().preset_can_runtime_stop(rt)


def can_runtime_wait_stopped(rt, wait_timeout_ms=1000):
    """Returns True when stopped, False on PRESET_ERR_WAIT_TIMEOUT."""
    return _wait_result(lib().preset_can_runtime_wait_stopped(rt, wait_timeout_ms), "preset_can_runtime_wait_stopped")


def can_runtime_close(rt):
    if rt:
        lib().preset_can_runtime_close(byref(rt))


def can_runtime_shutdown(rt, wait_timeout_ms=2000):
    """stop + wait_stopped + close."""
    if not rt:
        return
    can_runtime_stop(rt)
    if not can_runtime_wait_stopped(rt, wait_timeout_ms):
        raise PresetError(PRESET_ERR_WAIT_TIMEOUT, "runtime did not stop in time", "can_runtime_shutdown")
    can_runtime_close(rt)


def can_observer_new(rt, capacity=4096, rx=True, tx=True):
    opts = PresetCanObserverOptions(capacity, int(bool(rx)), int(bool(tx)))
    obs = ObserverPtr()
    lib().preset_can_observer_new(rt, byref(opts), byref(obs))
    return obs


def can_observer_try_read(obs, max_events=256):
    arr = (PresetCanCaptureEvent * max_events)()
    n = c_size_t(0)
    lib().preset_can_observer_try_read(obs, arr, max_events, byref(n))
    return list(arr[:n.value])


def can_observer_get_stats(obs):
    stats = PresetRxStats()
    lib().preset_can_observer_get_stats(obs, byref(stats))
    return stats


def can_observer_close(obs):
    if obs:
        lib().preset_can_observer_close(byref(obs))


def can_periodic_start(rt, frames, period_ms):
    items = list(frames)
    if not 1 <= len(items) <= 64:
        raise ValueError("periodic frame count must be between 1 and 64")
    if period_ms < 1:
        raise ValueError("period_ms must be at least 1")
    arr = (PresetCanFrameEx * len(items))(*items)
    periodic = PeriodicPtr()
    lib().preset_can_periodic_start(rt, arr, len(items), period_ms, byref(periodic))
    return periodic


def can_periodic_cancel(periodic):
    if periodic:
        lib().preset_can_periodic_cancel(periodic)


def can_periodic_close(periodic):
    if periodic:
        lib().preset_can_periodic_close(byref(periodic))


# ---- Diagnostic requests ----

def request_timeouts(p2_ms=1000, p2_star_ms=5000, total_ms=30000):
    return PresetRequestTimeouts(p2_ms, p2_star_ms, total_ms)


def can_diag_config(physical_id=0x7E0, response_id=0x7E8, functional_id=0x7DF, addressing=PRESET_ADDRESS_PHYSICAL,
                    padding_byte=0xCC, padding_enabled=True, block_size=0, st_min_ms=0, n_bs_ms=1000, n_cr_ms=1000,
                    max_pdu_len=4095, max_wait_frames=10, tx_st_min_override_ms=0,
                    tx_st_min_override_enabled=False, manual_flow_control=False):
    c = PresetCanDiagnosticConfig()
    c.physical_id, c.response_id, c.functional_id = physical_id, response_id, functional_id
    c.n_bs_ms, c.n_cr_ms, c.st_min_ms, c.max_pdu_len = n_bs_ms, n_cr_ms, st_min_ms, max_pdu_len
    c.tx_st_min_override_ms = tx_st_min_override_ms
    c.addressing, c.padding_enabled, c.padding_byte = addressing, int(bool(padding_enabled)), padding_byte
    c.block_size, c.max_wait_frames = block_size, max_wait_frames
    c.tx_st_min_override_enabled = int(bool(tx_st_min_override_enabled))
    c.manual_flow_control = int(bool(manual_flow_control))
    return c


def can_request_start(rt, config, timeouts, pdu):
    buf, n = _u8buf(pdu)
    req = RequestPtr()
    lib().preset_can_request_start(rt, byref(config), byref(timeouts), buf, n, byref(req))
    return req


def lin_request_start(client, timeouts, pdu):
    buf, n = _u8buf(pdu)
    req = RequestPtr()
    lib().preset_lin_request_start(client, byref(timeouts), buf, n, byref(req))
    return req


def request_get_info(req):
    info = PresetDiagnosticRequestInfo()
    lib().preset_request_get_info(req, byref(info))
    return info


def request_cancel(req):
    lib().preset_request_cancel(req)


def _wait_result(rc, func):
    if rc == PRESET_ERR_WAIT_TIMEOUT:
        return False
    if rc < 0:
        raise PresetError(rc, last_error(), func)
    return True


def request_wait(req, wait_timeout_ms):
    """Returns True when the request reached a terminal state, False if only this wait expired (-13)."""
    return _wait_result(lib().preset_request_wait(req, wait_timeout_ms), "preset_request_wait")


def request_copy_response(req):
    """Response bytes, or None if the request is not terminal yet (PRESET_ERR_NOT_READY)."""
    rc, data = _copy_bytes(lib().preset_request_copy_response, req)
    if rc == PRESET_ERR_NOT_READY:
        return None
    if rc < 0:
        raise PresetError(rc, request_copy_error(req), "preset_request_copy_response")
    return data


def request_copy_error(req):
    rc, data = _copy_bytes(lib().preset_request_copy_error, req)
    return data.decode("utf-8", "replace")


def request_close(req):
    if req:
        lib().preset_request_close(byref(req))


def _finish_request(req, wait_ms):
    try:
        if not request_wait(req, wait_ms):
            request_cancel(req)
            request_wait(req, 1000)
        info = request_get_info(req)
        response = request_copy_response(req)
        if info.outcome in (PRESET_OUTCOME_ERROR, PRESET_OUTCOME_TIMEOUT, PRESET_OUTCOME_CANCELLED) and info.error_code < 0:
            err = PresetError(info.error_code, request_copy_error(req), "uds_request")
            err.request_info = info
            err.response = response if response is not None else b""
            raise err
        return info, response if response is not None else b""
    finally:
        request_close(req)


def uds_request(runtime, cfg, timeouts, pdu, wait_ms=35000):
    """CAN UDS: start, wait, read, close. Returns (PresetDiagnosticRequestInfo, response bytes).

    A UDS negative response (7F xx NRC) is returned normally: check info.outcome / info.last_nrc.
    Transport errors, timeouts and cancellation raise PresetError with the request's own error text.
    """
    return _finish_request(can_request_start(runtime, cfg, timeouts, pdu), wait_ms)


def lin_uds_request(client, timeouts, pdu, wait_ms=35000):
    """LIN UDS version of uds_request."""
    return _finish_request(lin_request_start(client, timeouts, pdu), wait_ms)


OUTCOME_NAMES = {v: k for k, v in globals().items() if k.startswith("PRESET_OUTCOME_")}
REQUEST_STATE_NAMES = {v: k for k, v in globals().items() if k.startswith("PRESET_REQUEST_")}
BACKEND_NAMES = {v: k for k, v in globals().items() if k.startswith("PRESET_CAN_BACKEND_")}
RUNTIME_STATE_NAMES = {v: k for k, v in globals().items() if k.startswith("PRESET_RUNTIME_")}
TIMEOUT_KIND_NAMES = {v: k for k, v in globals().items() if k.startswith("PRESET_TIMEOUT_")}

UDS_NRC_NAMES = {
    0x10: "generalReject",
    0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported",
    0x13: "incorrectMessageLengthOrInvalidFormat",
    0x14: "responseTooLong",
    0x21: "busyRepeatRequest",
    0x22: "conditionsNotCorrect",
    0x24: "requestSequenceError",
    0x25: "noResponseFromSubnetComponent",
    0x26: "failurePreventsExecutionOfRequestedAction",
    0x31: "requestOutOfRange",
    0x33: "securityAccessDenied",
    0x35: "invalidKey",
    0x36: "exceedNumberOfAttempts",
    0x37: "requiredTimeDelayNotExpired",
    0x70: "uploadDownloadNotAccepted",
    0x71: "transferDataSuspended",
    0x72: "generalProgrammingFailure",
    0x73: "wrongBlockSequenceCounter",
    0x78: "requestCorrectlyReceived-ResponsePending",
    0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
    0x81: "rpmTooHigh",
    0x82: "rpmTooLow",
    0x83: "engineIsRunning",
    0x84: "engineIsNotRunning",
    0x85: "engineRunTimeTooLow",
    0x86: "temperatureTooHigh",
    0x87: "temperatureTooLow",
    0x88: "vehicleSpeedTooHigh",
    0x89: "vehicleSpeedTooLow",
    0x8A: "throttlePedalTooHigh",
    0x8B: "throttlePedalTooLow",
    0x8C: "transmissionRangeNotInNeutral",
    0x8D: "transmissionRangeNotInGear",
    0x8F: "brakeSwitchNotClosed",
    0x90: "shifterLeverNotInPark",
    0x91: "torqueConverterClutchLocked",
    0x92: "voltageTooHigh",
    0x93: "voltageTooLow",
}
