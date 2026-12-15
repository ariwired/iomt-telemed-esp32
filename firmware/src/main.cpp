// ============================================================
// FIRMWARE DE PRODUÇÃO: ESP32 + MAX30102 + DS18B20 + LEDs, publicando via MQTT no nó de névoa.
//
// Usa o que foi validado nos testes isolados (src_tests/):
//   - DS18B20: offset de calibração e espera pela estabilização térmica antes de aceitar a leitura
//     (docs/DOC_DS18B20.md e docs/experiments/experimento_calibracao_ds18b20.txt).
//   - MAX30102: algoritmo RF (algorithm_by_RF), que rejeita janelas sem periodicidade ou com baixa
//     correlação entre os canais IR e RED (docs/DOC_MAX20102.md). O algoritmo padrão da Maxim
//     marcava como válidos artefatos como SpO2 = 64% e FC = 166 bpm.
//
// Leitura sem qualidade vai como null no payload, nunca como 0: o backend trata null como
// "sem medição", e um 0 podia ser confundido com valor medido.
// ============================================================

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <Wire.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include "MAX30105.h"
#include "algorithm_by_RF.h"
#include "config.h"

// Diferença entre o termômetro de referência e a leitura estabilizada do DS18B20.
// É específica de cada sensor e do local de contato: defina no config.h após calibrar.
#ifndef OFFSET_CALIBRACAO_TEMP
#define OFFSET_CALIBRACAO_TEMP 1.57f
#endif

// Estabilização térmica: 5 leituras seguidas variando menos de 0,10 °C (~10 s de contato).
const float LIMIAR_ESTAVEL_C = 0.10f;
const int AMOSTRAS_ESTAVEIS = 5;
const unsigned long TEMP_CICLO_MS = 2000;
const unsigned long TEMP_CONVERSAO_MS = 750; // resolução de 12 bits

// Faixas fisiologicamente plausíveis, as mesmas do backend e do ml-api. Não são limiares
// clínicos: uma SpO2 de 80% ou uma FC de 170 bpm são graves e precisam chegar ao backend.
const float SPO2_MIN = 50.0f;
const float SPO2_MAX = 100.0f;

// Detecção de dedo pelo nível DC do canal IR.
const uint32_t IR_DEDO_MIN = 20000;
const uint32_t IR_SATURADO = 200000;

const unsigned long PUBLICACAO_MS = 5000;
const unsigned long HOLD_TIMEOUT_MS = 8000;
const float ALPHA_FC = 0.3f;

OneWire oneWire(PIN_TEMP);
DallasTemperature tempSensor(&oneWire);
MAX30105 particleSensor;

WiFiClient espClient;
PubSubClient client(espClient);

uint32_t irBuffer[BUFFER_SIZE];
uint32_t redBuffer[BUFFER_SIZE];

// Último valor válido de cada sinal e quando foi medido.
int32_t ultimaSpo2Valida = 0;
int32_t ultimaFcValida = 0;
unsigned long instanteSpo2Valida = 0;
unsigned long instanteFcValida = 0;
float fcSuavizada = 0;
bool dedoPresente = false;
float ultimaCorrelacao = 0;

// Estado do DS18B20.
bool conversaoEmAndamento = false;
unsigned long instanteRequisicaoTemp = 0;
float tempBrutaAnterior = NAN;
float tempBrutaAtual = NAN;
int contadorEstavel = 0;
bool tempEstavel = false;

unsigned long ultimaPublicacao = 0;

void setup_wifi() {
  delay(10);
  Serial.print("Conectando a ");
  Serial.println(WIFI_SSID);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi conectado");
}

void reconnect() {
  while (!client.connected()) {
    Serial.print("Tentando conexao MQTT...");
    if (client.connect(MQTT_CLIENT_ID)) {
      Serial.println("conectado ao Fog Node");
    } else {
      Serial.print("falhou, rc=");
      Serial.print(client.state());
      Serial.println(" tentando novamente em 2 segundos");
      delay(2000);
    }
  }
}

// Alerta visual local, independente da rede. temp = NAN quando não há leitura estável.
void updateAlerts(float temp, int32_t spo2_val) {
  digitalWrite(PIN_LED_GREEN, LOW);
  digitalWrite(PIN_LED_YELLOW, LOW);
  digitalWrite(PIN_LED_RED, LOW);

  if (spo2_val <= 0) return;

  if (spo2_val < 90 || temp > 38.5) {
    digitalWrite(PIN_LED_RED, HIGH);
  } else if (spo2_val < 95 || temp > 37.5) {
    digitalWrite(PIN_LED_YELLOW, HIGH);
  } else {
    digitalWrite(PIN_LED_GREEN, HIGH);
  }
}

// Leitura não bloqueante do DS18B20: pede a conversão, espera 750 ms e lê.
void atualizarTemperatura(unsigned long agora) {
  if (!conversaoEmAndamento) {
    if (agora - instanteRequisicaoTemp >= TEMP_CICLO_MS) {
      tempSensor.requestTemperatures();
      conversaoEmAndamento = true;
      instanteRequisicaoTemp = agora;
    }
    return;
  }
  if (agora - instanteRequisicaoTemp < TEMP_CONVERSAO_MS) return;
  conversaoEmAndamento = false;

  float bruta = tempSensor.getTempCByIndex(0);

  // -127 = sensor desconectado; 85 = valor de power-on, o sensor não chegou a converter.
  if (bruta == DEVICE_DISCONNECTED_C || bruta == 85.0f) {
    contadorEstavel = 0;
    tempEstavel = false;
    tempBrutaAnterior = NAN;
    tempBrutaAtual = NAN;
    return;
  }

  if (!isnan(tempBrutaAnterior) && fabsf(bruta - tempBrutaAnterior) < LIMIAR_ESTAVEL_C) {
    contadorEstavel++;
  } else {
    contadorEstavel = 0;
  }
  tempBrutaAnterior = bruta;
  tempBrutaAtual = bruta;
  tempEstavel = contadorEstavel >= AMOSTRAS_ESTAVEIS;
}

// Desliza a janela de 100 amostras (4 s a 25 Hz) em 25 amostras e reavalia SpO2 e FC.
void atualizarOximetria(unsigned long agora) {
  for (int i = 25; i < BUFFER_SIZE; i++) {
    redBuffer[i - 25] = redBuffer[i];
    irBuffer[i - 25] = irBuffer[i];
  }
  for (int i = BUFFER_SIZE - 25; i < BUFFER_SIZE; i++) {
    while (particleSensor.available() == false) particleSensor.check();
    redBuffer[i] = particleSensor.getRed();
    irBuffer[i] = particleSensor.getIR();
    particleSensor.nextSample();
  }

  float spo2; int8_t spo2Valida;
  int32_t fc; int8_t fcValida;
  float razaoAutocorrelacao, correlacao;
  rf_heart_rate_and_oxygen_saturation(irBuffer, BUFFER_SIZE, redBuffer, &spo2, &spo2Valida,
                                      &fc, &fcValida, &razaoAutocorrelacao, &correlacao);
  ultimaCorrelacao = correlacao;

  uint32_t ir = irBuffer[BUFFER_SIZE - 1];
  dedoPresente = ir > IR_DEDO_MIN && ir < IR_SATURADO;

  // O RF já limita a FC a [MIN_HR, MAX_HR] = [40, 180] bpm pela busca de periodicidade.
  if (dedoPresente && fcValida) {
    if (fcSuavizada == 0) fcSuavizada = fc;
    fcSuavizada = ALPHA_FC * fc + (1.0f - ALPHA_FC) * fcSuavizada;
    ultimaFcValida = (int32_t)lroundf(fcSuavizada);
    instanteFcValida = agora;
  }

  if (dedoPresente && spo2Valida && spo2 >= SPO2_MIN && spo2 <= SPO2_MAX) {
    ultimaSpo2Valida = (int32_t)lroundf(spo2);
    instanteSpo2Valida = agora;
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(PIN_LED_GREEN, OUTPUT);
  pinMode(PIN_LED_YELLOW, OUTPUT);
  pinMode(PIN_LED_RED, OUTPUT);

  Wire.begin(21, 22);

  tempSensor.begin();
  tempSensor.setWaitForConversion(false);
  if (tempSensor.getDeviceCount() == 0) {
    Serial.println("Aviso: nenhum DS18B20 no barramento OneWire. A temperatura vai como null.");
  }

  if (!particleSensor.begin(Wire, I2C_SPEED_FAST)) {
    Serial.println("Erro Crítico: MAX30102 não encontrado na via I2C! Verifique os jumpers.");
    while (1);
  }

  // 100 amostras/s com média de 4 = 25 Hz efetivos, a taxa que o algoritmo RF espera (FS = 25).
  byte ledBrightness = 60;
  byte sampleAverage = 4;
  byte ledMode = 2;
  int sampleRate = 100;
  int pulseWidth = 411;
  int adcRange = 4096;
  particleSensor.setup(ledBrightness, sampleAverage, ledMode, sampleRate, pulseWidth, adcRange);

  setup_wifi();
  client.setServer(MQTT_SERVER, MQTT_PORT);

  Serial.println("Preenchendo buffer inicial do MAX30102...");
  for (int i = 0; i < BUFFER_SIZE; i++) {
    while (particleSensor.available() == false) particleSensor.check();
    redBuffer[i] = particleSensor.getRed();
    irBuffer[i] = particleSensor.getIR();
    particleSensor.nextSample();
  }
  Serial.print("Buffer preenchido! Offset de calibração do DS18B20: +");
  Serial.println(OFFSET_CALIBRACAO_TEMP, 2);
}

void loop() {
  if (!client.connected()) reconnect();
  client.loop();

  unsigned long agora = millis();
  atualizarOximetria(agora);
  atualizarTemperatura(millis());

  agora = millis();
  if (agora - ultimaPublicacao < PUBLICACAO_MS) return;
  ultimaPublicacao = agora;

  bool spo2Ok = dedoPresente && instanteSpo2Valida > 0 && (agora - instanteSpo2Valida < HOLD_TIMEOUT_MS);
  bool fcOk = dedoPresente && instanteFcValida > 0 && (agora - instanteFcValida < HOLD_TIMEOUT_MS);
  float tempCalibrada = tempEstavel ? tempBrutaAtual + OFFSET_CALIBRACAO_TEMP : NAN;

  if (!fcOk) fcSuavizada = 0;

  if (spo2Ok) {
    updateAlerts(tempCalibrada, ultimaSpo2Valida);
  } else {
    updateAlerts(NAN, 0);
  }

  char spo2Txt[8], fcTxt[8], tempTxt[12];
  if (spo2Ok) snprintf(spo2Txt, sizeof(spo2Txt), "%ld", (long)ultimaSpo2Valida);
  else strcpy(spo2Txt, "null");
  if (fcOk) snprintf(fcTxt, sizeof(fcTxt), "%ld", (long)ultimaFcValida);
  else strcpy(fcTxt, "null");
  if (!isnan(tempCalibrada)) snprintf(tempTxt, sizeof(tempTxt), "%.2f", tempCalibrada);
  else strcpy(tempTxt, "null");

  char payloadBuffer[128];
  snprintf(payloadBuffer, sizeof(payloadBuffer),
           "{\"paciente_id\": \"%s\", \"spo2\": %s, \"fc\": %s, \"temp\": %s}",
           PACIENTE_ID, spo2Txt, fcTxt, tempTxt);

  client.publish(MQTT_TOPIC, payloadBuffer);

  Serial.print("Telemed Edge-to-Fog: ");
  Serial.println(payloadBuffer);

  // Linha de diagnóstico para a validação contra equipamento de referência
  // (docs/experiments/bland_altman/PROTOCOLO.md): t_ms;spo2;fc;temp_bruta;temp_calibrada;estavel;correlacao_ppg
  Serial.printf("VAL;%lu;%s;%s;%.2f;%s;%d;%.3f\n", agora, spo2Txt, fcTxt,
                isnan(tempBrutaAtual) ? -127.0f : tempBrutaAtual, tempTxt, tempEstavel ? 1 : 0,
                ultimaCorrelacao);
}
