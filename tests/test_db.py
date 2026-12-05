from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from openbustest.db import DatabaseRegistry, DbcDatabase, LdfDatabase


SAMPLE_DBC = """\
VERSION ""

NS_ :

BS_:

BU_: ECM BCM

BO_ 256 EngineData: 8 ECM
 SG_ EngineSpeed : 0|16@1+ (0.25,0) [0|16383.75] "rpm" BCM
 SG_ GearState : 16|4@1+ (1,0) [0|15] "" BCM
 SG_ EngineTemp : 24|8@1+ (1,-40) [-40|215] "degC" BCM

CM_ BO_ 256 "发动机状态报文";
CM_ SG_ 256 EngineSpeed "发动机转速";
VAL_ 256 GearState 0 "Park" 1 "Reverse" 2 "Neutral" 3 "Drive" ;
"""

SAMPLE_LDF_21 = """\
LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;

Nodes {
    Master: BCM, 5 ms, 0.1 ms;
    Slaves: DoorRL, SeatECU;
}

Signals {
    WindowCmd: 2, 0, BCM, DoorRL;
    TargetPos: 8, 0, BCM, DoorRL;
    ActualPos: 8, 0, DoorRL, BCM;
    MotorTemp: 8, 40, DoorRL, BCM;
}

Diagnostic_signals {
    MasterReqB0: 8, 0;
    MasterReqB1: 8, 0;
    MasterReqB2: 8, 0;
    MasterReqB3: 8, 0;
    MasterReqB4: 8, 0;
    MasterReqB5: 8, 0;
    MasterReqB6: 8, 0;
    MasterReqB7: 8, 0;
    SlaveRespB0: 8, 0;
    SlaveRespB1: 8, 0;
    SlaveRespB2: 8, 0;
    SlaveRespB3: 8, 0;
    SlaveRespB4: 8, 0;
    SlaveRespB5: 8, 0;
    SlaveRespB6: 8, 0;
    SlaveRespB7: 8, 0;
}

Frames {
    DoorCtrlFrame: 0x10, BCM, 2 {
        WindowCmd, 0;
        TargetPos, 8;
    }
    DoorStatusFrame: 0x11, DoorRL, 2 {
        ActualPos, 0;
        MotorTemp, 8;
    }
}

Diagnostic_frames {
    MasterReq: 0x3C {
        MasterReqB0, 0;
        MasterReqB1, 8;
        MasterReqB2, 16;
        MasterReqB3, 24;
        MasterReqB4, 32;
        MasterReqB5, 40;
        MasterReqB6, 48;
        MasterReqB7, 56;
    }
    SlaveResp: 0x3D {
        SlaveRespB0, 0;
        SlaveRespB1, 8;
        SlaveRespB2, 16;
        SlaveRespB3, 24;
        SlaveRespB4, 32;
        SlaveRespB5, 40;
        SlaveRespB6, 48;
        SlaveRespB7, 56;
    }
}

Node_attributes {
    DoorRL {
        LIN_protocol = "2.1";
        configured_NAD = 0x20;
        initial_NAD = 0x20;
        product_id = 0x001E, 0x0001, 1;
        P2_min = 50 ms;
        ST_min = 0 ms;
        configurable_frames {
            DoorCtrlFrame;
            DoorStatusFrame;
        }
    }
    SeatECU {
        LIN_protocol = "2.1";
        configured_NAD = 0x21;
        initial_NAD = 0x21;
        product_id = 0x001E, 0x0002, 1;
        P2_min = 50 ms;
        ST_min = 0 ms;
    }
}

Schedule_tables {
    NormalTable {
        DoorCtrlFrame delay 10 ms;
        DoorStatusFrame delay 10 ms;
    }
}

Signal_encoding_types {
    WindowCmdEnc {
        logical_value, 0, "Idle";
        logical_value, 1, "Up";
        logical_value, 2, "Down";
    }
    PercentEnc {
        physical_value, 0, 200, 0.5, 0, "%";
    }
    TempEnc {
        physical_value, 0, 255, 1, -40, "degC";
    }
}

Signal_representation {
    WindowCmdEnc: WindowCmd;
    PercentEnc: TargetPos, ActualPos;
    TempEnc: MotorTemp;
}
"""


class DbcAndLdfParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dbc_utf8 = os.path.join(self._tmp.name, "powertrain.dbc")
        self.dbc_gbk = os.path.join(self._tmp.name, "powertrain_gbk.dbc")
        self.ldf_path = os.path.join(self._tmp.name, "door_lin21.ldf")
        with open(self.dbc_utf8, "w", encoding="utf-8") as fh:
            fh.write(SAMPLE_DBC)
        with open(self.dbc_gbk, "w", encoding="gb18030") as fh:
            fh.write(SAMPLE_DBC)
        with open(self.ldf_path, "w", encoding="utf-8") as fh:
            fh.write(SAMPLE_LDF_21)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dbc_load_gbk_fallback_inspect_and_codec(self) -> None:
        dbc = DbcDatabase(self.dbc_gbk)
        self.assertEqual(dbc.encoding, "gb18030")
        summary = dbc.summary()
        self.assertEqual(summary["message_count"], 1)
        self.assertEqual(summary["signal_count"], 3)
        self.assertIn("ECM", summary["nodes"])

        detail = dbc.inspect(message="0x100")["message"]
        self.assertEqual(detail["name"], "EngineData")
        self.assertEqual(detail["can_id"], 0x100)
        self.assertEqual(detail["comment"], "发动机状态报文")

        sig_hits = dbc.inspect(signal="speed")
        self.assertEqual(sig_hits["count"], 1)
        self.assertEqual(sig_hits["matches"][0]["name"], "EngineSpeed")

        node_info = dbc.inspect(node="ECM")
        self.assertEqual(node_info["tx_count"], 1)

        encoded = dbc.encode("EngineData", {"EngineSpeed": 1500.0, "GearState": "Drive", "EngineTemp": 90})
        self.assertEqual(encoded["can_id"], 0x100)
        self.assertEqual(encoded["data_length"], 8)

        decoded = dbc.decode(0x100, bytes(encoded["data_bytes"]))
        self.assertAlmostEqual(decoded["signals"]["EngineSpeed"], 1500.0)
        self.assertEqual(decoded["signals"]["GearState"], "Drive")
        self.assertEqual(decoded["signals"]["EngineTemp"], 90)

        # Partial signal dict fills remaining signals with default 0/initial
        partial = dbc.encode(0x100, {"EngineSpeed": 1000.0})
        decoded_partial = dbc.decode("EngineData", bytes(partial["data_bytes"]))
        self.assertAlmostEqual(decoded_partial["signals"]["EngineSpeed"], 1000.0)
        self.assertEqual(decoded_partial["signals"]["GearState"], "Park")

    def test_ldf_lin21_parse_inspect_schedule_and_codec(self) -> None:
        ldf = LdfDatabase(self.ldf_path)
        summary = ldf.summary()
        self.assertEqual(summary["kind"], "ldf")
        self.assertEqual(summary["baudrate"], 19200)
        self.assertEqual(summary["master"]["name"], "BCM")
        self.assertEqual(len(summary["slaves"]), 2)
        self.assertEqual(summary["slaves"][0]["configured_nad_hex"], "0x20")
        self.assertEqual(summary["schedule_tables"], ["NormalTable"])

        frame_detail = ldf.inspect(message="0x10")["frame"]
        self.assertEqual(frame_detail["name"], "DoorCtrlFrame")
        self.assertEqual(frame_detail["length"], 2)
        self.assertEqual(len(frame_detail["signals"]), 2)

        sched = ldf.inspect(schedule="NormalTable")["schedule_table"]
        self.assertEqual(sched["entry_count"], 2)
        self.assertEqual(sched["entries"][0]["frame"], "DoorCtrlFrame")

        encoded = ldf.encode("DoorCtrlFrame", {"WindowCmd": "Up", "TargetPos": 50.0})
        self.assertEqual(encoded["frame_id"], 0x10)
        self.assertEqual(encoded["data_bytes"], [1, 100])

        decoded = ldf.decode(0x10, bytes(encoded["data_bytes"]))
        self.assertEqual(decoded["frame"], "DoorCtrlFrame")
        self.assertEqual(decoded["signals"]["WindowCmd"], "Up")
        self.assertAlmostEqual(decoded["signals"]["TargetPos"], 50.0)

        # Unspecified signal preserves LDF init_value (MotorTemp init raw 40 -> 0 degC)
        status_enc = ldf.encode("DoorStatusFrame", {"ActualPos": 25.0})
        status_dec = ldf.decode("DoorStatusFrame", bytes(status_enc["data_bytes"]))
        self.assertAlmostEqual(status_dec["signals"]["ActualPos"], 25.0)
        self.assertEqual(status_dec["signals"]["MotorTemp"], 0)

    def test_registry_auto_detect_and_lifecycle(self) -> None:
        reg = DatabaseRegistry()
        dbc_info = reg.load(self.dbc_utf8, alias="pt")
        ldf_info = reg.load(self.ldf_path)
        self.assertEqual(dbc_info["db_id"], "pt")
        self.assertEqual(ldf_info["db_id"], "ldf-door_lin21")

        listed = reg.list_databases()
        self.assertEqual(listed["count"], 2)

        reg.bind_session("can-1", "pt")
        self.assertEqual(reg.bound_db_id("can-1"), "pt")
        unloaded = reg.unload("pt")
        self.assertEqual(unloaded["unbound_sessions"], ["can-1"])
        self.assertIsNone(reg.bound_db_id("can-1"))


if __name__ == "__main__":
    unittest.main()
