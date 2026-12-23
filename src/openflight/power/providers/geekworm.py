"""Low-level reader for Geekworm X1202 and X1206 UPS boards."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..models import PowerSample

FUEL_GAUGE_ADDRESS = 0x36
VCELL_REGISTER = 0x02
SOC_REGISTER = 0x04


class SMBusLike(Protocol):  # pylint: disable=unnecessary-ellipsis
    """Subset of smbus2 used by the MAX17043 fuel gauge reader."""

    def read_i2c_block_data(self, address: int, register: int, length: int) -> list[int]:
        """Read a contiguous register block."""
        ...  # pylint: disable=unnecessary-ellipsis

    def close(self) -> None:
        """Close the bus."""
        ...  # pylint: disable=unnecessary-ellipsis


class DigitalInputLike(Protocol):  # pylint: disable=unnecessary-ellipsis
    """Subset of gpiozero DigitalInputDevice used for AC detection."""

    @property
    def value(self) -> int:
        """Return the current digital input value."""
        ...  # pylint: disable=unnecessary-ellipsis

    def close(self) -> None:
        """Release the input."""
        ...  # pylint: disable=unnecessary-ellipsis


def _read_register(bus: SMBusLike, address: int, register: int) -> tuple[int, int]:
    data = bus.read_i2c_block_data(address, register, 2)
    if len(data) != 2:
        raise OSError(
            f"Geekworm fuel gauge register 0x{register:02x} returned {len(data)} bytes; expected 2"
        )
    return data[0], data[1]


def read_fuel_gauge(
    bus_number: int = 1,
    *,
    address: int = FUEL_GAUGE_ADDRESS,
    bus: SMBusLike | None = None,
) -> tuple[float, float]:
    """Decode battery percent and voltage from the X1202/X1206 fuel gauge.

    The gauge is raw I2C (MAX17043-compatible register map at 0x36), not a
    Linux power_supply device. The server reader and the battery guard's
    I2C fallback share this decode so the register math lives in one place.

    Returns ``(battery_percent, battery_voltage_v)`` and raises ``OSError``
    on an out-of-range reading rather than passing nonsense to the shutdown
    logic.
    """
    owns_bus = bus is None
    if bus is None:
        from smbus2 import SMBus  # pylint: disable=import-error,import-outside-toplevel

        bus = SMBus(bus_number)
    try:
        voltage_msb, voltage_lsb = _read_register(bus, address, VCELL_REGISTER)
        soc_msb, soc_lsb = _read_register(bus, address, SOC_REGISTER)
    finally:
        if owns_bus:
            bus.close()

    voltage_raw = (voltage_msb << 4) | (voltage_lsb >> 4)
    voltage_v = voltage_raw * 0.00125
    battery_percent = soc_msb + (soc_lsb / 256.0)

    if not 0.0 <= voltage_v <= 5.0:
        raise OSError(f"Geekworm battery voltage is invalid: {voltage_v:.3f}V")
    if not 0.0 <= battery_percent <= 110.0:
        raise OSError(f"Geekworm battery percentage is invalid: {battery_percent:.2f}%")

    return battery_percent, voltage_v


def _find_mains_online_file(root: Path) -> Path | None:
    """Locate a Mains power_supply's ``online`` file, if one exists."""
    if not root.is_dir():
        return None
    for candidate in sorted(root.iterdir()):
        try:
            supply_type = (candidate / "type").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            continue
        if supply_type != "Mains":
            continue
        online = candidate / "online"
        if online.is_file():
            return online
    return None


class _MainsOnlineAcSource:
    """Adapter state from a Mains power_supply's ``online`` file.

    The geekworm-x120x overlay's kernel charger driver claims GPIO6 and
    exports the same state here, so a gpiozero claim of the pin fails with
    "GPIO busy"; reading the file is the native path and never touches it.
    """

    def __init__(self, online_path: Path) -> None:
        self._online_path = online_path

    @property
    def value(self) -> int:
        return int(self._online_path.read_text(encoding="ascii").strip())

    def close(self) -> None:
        """Sysfs reads hold no resources between samples."""


class GeekwormPowerReader:
    """Read battery state shared by the X1202 and X1206.

    Both boards expose a MAX17043-compatible fuel gauge at I2C address 0x36
    and signal an external adapter by driving GPIO6 high. When the
    geekworm-x120x overlay is loaded its kernel charger driver owns GPIO6
    and exports the state as a Mains power_supply; adapter state is then
    read from sysfs, and the gpiozero claim of GPIO6 is only the fallback
    for boards without the overlay.
    """

    DEFAULT_ADDRESS = FUEL_GAUGE_ADDRESS
    AC_DETECT_PIN = 6

    def __init__(
        self,
        *,
        bus_number: int = 1,
        address: int = DEFAULT_ADDRESS,
        bus: SMBusLike | None = None,
        ac_input: DigitalInputLike | None = None,
        power_supply_path: Path = Path("/sys/class/power_supply"),
    ):
        owns_bus = bus is None
        if bus is None:
            from smbus2 import SMBus  # pylint: disable=import-error,import-outside-toplevel

            bus = SMBus(bus_number)
        if ac_input is None:
            mains_online = _find_mains_online_file(power_supply_path)
            if mains_online is not None:
                ac_input = _MainsOnlineAcSource(mains_online)
            else:
                try:
                    from gpiozero import (  # pylint: disable=import-error,import-outside-toplevel
                        DigitalInputDevice,
                    )

                    from ...gpio_factory import ensure_lgpio_pin_factory

                    ensure_lgpio_pin_factory()
                    # GPIO6 is high when the adapter is present. A pull-down
                    # keeps a disconnected or failed pogo contact in the safe
                    # "unplugged" state.
                    ac_input = DigitalInputDevice(self.AC_DETECT_PIN, pull_up=False)
                except Exception:
                    if owns_bus:
                        bus.close()
                    raise

        self.bus = bus
        self.ac_input = ac_input
        self.address = address
        self._closed = False

    def read(self) -> PowerSample:
        """Read and validate battery percentage, voltage, and adapter state."""
        battery_percent, voltage_v = read_fuel_gauge(address=self.address, bus=self.bus)
        return PowerSample(
            battery_percent=min(100.0, battery_percent),
            battery_voltage_v=voltage_v,
            external_power=bool(self.ac_input.value),
        )

    def close(self) -> None:
        """Release the I2C and GPIO resources."""
        if self._closed:
            return
        self._closed = True
        try:
            self.ac_input.close()
        finally:
            self.bus.close()
