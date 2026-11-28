import asyncio
import struct
import bluetooth
import aioble
from machine import Pin, I2C
import neopixel

# ==========================================
# HARDWARE CONFIGURATION
# ==========================================
NEOPIXEL_PIN = 2
NUM_PIXELS = 9

I2C_SDA_PIN = 6
I2C_SCL_PIN = 7
MCP23017_ADDR = 0x20

# MCP23017 Registers (IOCON.BANK = 0 default)
REG_IODIRA = 0x00
REG_IODIRB = 0x01
REG_OLATA  = 0x14
REG_OLATB  = 0x15

# BLE UUIDs (Must match index.html)
SERVICE_UUID = bluetooth.UUID("19b10000-e8f2-537e-4f6c-d104768a1214")
CHAR_UUID    = bluetooth.UUID("19b10001-e8f2-537e-4f6c-d104768a1214")
DEVICE_NAME  = "ESP32-C3-Lights"

# ==========================================
# INITIALIZE HARDWARE
# ==========================================
np = neopixel.NeoPixel(Pin(NEOPIXEL_PIN, Pin.OUT), NUM_PIXELS)
i2c = I2C(0, sda=Pin(I2C_SDA_PIN), scl=Pin(I2C_SCL_PIN), freq=100000)

# State buffer: 27 bytes (9x RGB) + 2 bytes (16-bit flame mask) = 29 bytes
current_state = bytearray(29)

def init_mcp23017():
    try:
        # Set all Port A (GPA0-7) and Port B (GPB0-7) pins as outputs (0x00)
        i2c.writeto_mem(MCP23017_ADDR, REG_IODIRA, b'\x00')
        i2c.writeto_mem(MCP23017_ADDR, REG_IODIRB, b'\x00')
        # Turn all outputs OFF initially
        i2c.writeto_mem(MCP23017_ADDR, REG_OLATA, b'\x00')
        i2c.writeto_mem(MCP23017_ADDR, REG_OLATB, b'\x00')
        print("MCP23017 initialized at 0x20")
    except Exception as e:
        print("MCP23017 init error:", e)

def apply_lighting_state(data):
    if len(data) < 29:
        print("Invalid payload length:", len(data))
        return

    # Save state for BLE read requests
    current_state[:] = data[:29]

    # 1. Update 9x WS2812D RGB LEDs
    for i in range(NUM_PIXELS):
        r = data[i * 3]
        g = data[i * 3 + 1]
        b = data[i * 3 + 2]
        np[i] = (r, g, b)
    np.write()

    # 2. Update 9x Flame LEDs via MCP23017
    # Byte 27 -> GPA0..GPA7 (Flames 1-8)
    # Byte 28 -> GPB0 (Flame 9, bit 0)
    port_a_mask = data[27]
    port_b_mask = data[28] & 0x01
    try:
        i2c.writeto_mem(MCP23017_ADDR, REG_OLATA, bytes([port_a_mask]))
        i2c.writeto_mem(MCP23017_ADDR, REG_OLATB, bytes([port_b_mask]))
    except Exception as e:
        print("MCP23017 write error:", e)

# ==========================================
# BLE SERVER & ASYNC LOOPS
# ==========================================
ble_service = aioble.Service(SERVICE_UUID)
state_char = aioble.Characteristic(
    ble_service,
    CHAR_UUID,
    read=True,
    write=True,
    write_no_response=True,
    capture=True
)
aioble.register_services(ble_service)

async def handle_writes():
    while True:
        try:
            connection, data = await state_char.written()
            apply_lighting_state(data)
            state_char.write(current_state)
        except Exception as e:
            print("Write handler error:", e)
            await asyncio.sleep_ms(100)

async def advertise_ble():
    while True:
        try:
            print("Advertising BLE as", DEVICE_NAME)
            async with await aioble.advertise(
                250_000,  # 250ms interval (power-friendly)
                name=DEVICE_NAME,
                services=[SERVICE_UUID],
            ) as connection:
                print("Connected to:", connection.device)
                await connection.disconnected()
                print("Disconnected")
        except Exception as e:
            print("Advertise error:", e)
            await asyncio.sleep_ms(500)

async def main():
    init_mcp23017()
    apply_lighting_state(current_state)  # Start with all LEDs off
    state_char.write(current_state)
    await asyncio.gather(
        advertise_ble(),
        handle_writes()
    )

asyncio.run(main())
