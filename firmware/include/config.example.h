#define WIFI_SSID "NOME_DA_TUA_REDE"
#define WIFI_PASSWORD "PASSWORD_DA_REDE"
#define MQTT_SERVER "192.168.X.X"
#define MQTT_PORT 1883
#define MQTT_CLIENT_ID "ESP32Client"
#define MQTT_TOPIC "hospital/fog/monitoramento"
#define PACIENTE_ID "TESTE_01"

// Pinos do protótipo (docs/Doc Sistema.md, seção 3.2)
#define PIN_TEMP 4
#define PIN_LED_GREEN 25
#define PIN_LED_YELLOW 26
#define PIN_LED_RED 27

// Calibração do DS18B20: offset = termômetro de referência - leitura estabilizada.
// 1.57 foi medido para o sensor do protótipo, na axila (docs/experiments/experimento_calibracao_ds18b20.txt).
// Outro sensor ou outro local de contato exige nova calibração.
#define OFFSET_CALIBRACAO_TEMP 1.57f
