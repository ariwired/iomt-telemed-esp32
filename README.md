# IoMT Telemed: Monitorização Preditiva com Edge & Fog Computing

![Spring Boot](https://img.shields.io/badge/Spring_Boot-F2F4F9?style=for-the-badge&logo=spring-boot)
![Docker](https://img.shields.io/badge/Docker-2CA5E0?style=for-the-badge&logo=docker&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-316192?style=for-the-badge&logo=postgresql&logoColor=white)
![MQTT](https://img.shields.io/badge/MQTT-660066?style=for-the-badge&logo=mqtt&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![C++](https://img.shields.io/badge/C++-00599C?style=for-the-badge&logo=c%2B%2B&logoColor=white)

Um sistema de Internet of Medical Things (IoMT) desenhado para a verificação de sinais vitais em tempo real, utilizando arquitetura distribuída (Edge e Fog Computing) e Machine Learning para classificação preditiva de risco.

---

## Arquitetura do Sistema

O projeto foi construído com foco na resiliência e baixa latência, dividindo a carga de processamento em diferentes camadas:

1. **Hardware:** Microcontrolador DOIT ESP32 DevKit V1 equipado com sensores MAX30102 e DS18B20. Possui lógica de *fallback* médico implementada em C++ para acionamento de alertas visuais (LEDs) imediatos em caso de sinais críticos, garantindo segurança mesmo em falhas de rede.
2. **Fog Computing:** Broker Eclipse Mosquitto orquestrando a mensageria MQTT (`hospital/fog/monitoramento`) para garantir uma ingestão de dados leve e assíncrona.
3. **Back-End:** API em Java (Spring Boot) que consome os dados do MQTT, realiza a persistência num banco de dados PostgreSQL e gere tarefas agendadas.
4. **Machine Learning:** Microsserviço Python (FastAPI) que aplica um modelo de *Random Forest* às amostras vitais, devolvendo um *Risk Score* e *Risk Level* atualizado.
5. **Front-End:** Dashboard interativo em React que consome os dados processados e exibe o estado do paciente em tempo real.

---

## Screenshots

### Monitoramento
Sinais vitais em tempo real (SpO₂, frequência cardíaca e temperatura), com faixa de referência, mínimo, média e máximo, além do risco clínico avaliado pelo modelo de IA.

![Tela de monitoramento do paciente](docs/images/screenshots/tela-monitoramento.png)

### Histórico
Leituras do paciente da mais recente para a mais antiga, com o nível de risco, a gravidade, a confiança do modelo e quem fez a avaliação.

![Tela de histórico de leituras](docs/images/screenshots/tela-historico.png)

---

## Dataset

O modelo é treinado com o MIMIC-III Clinical Database Demo v1.4, de acesso aberto no PhysioNet (https://physionet.org/content/mimiciii-demo/1.4/). Os mesmos arquivos estão no Kaggle, no dataset "MIMIC-III - Deep Reinforcement Learning" (https://www.kaggle.com/datasets/asjad99/mimiciii).

Para reproduzir, baixe e descompacte o demo e rode, dentro de `ml-api/`:

```bash
python prepare_data.py --mimic-dir caminho/para/mimic-iii-clinical-database-demo-1.4
python gerar_relatorio.py --dataset dataset_treino.csv
python train.py --dataset dataset_treino.csv --modelo RandomForest --balanceamento smote
python avaliar_alerta_precoce.py --dataset dataset_treino.csv
```

O `prepare_data.py` gera 13.141 janelas de 30 minutos de 98 pacientes. O `gerar_relatorio.py` compara os modelos em validação cruzada agrupada por paciente (leva cerca de 40 minutos). O `train.py` gera o `model.pkl` usado pelo ml-api. O `avaliar_alerta_precoce.py` testa se a tendência dos sinais ajuda a prever piora nas próximas horas (seção 6.4 de `docs/Doc Sistema.md`).

---

## Protótipo Interativo

Para testar a lógica de calibração e estabilização térmica da camada de borda sem a necessidade do hardware físico, uma simulação do circuito de temperatura está disponível no Wokwi. O MAX30102 (SpO2/BPM) não tem suporte nativo no simulador Wokwi, então esta simulação cobre **apenas o DS18B20 e os LEDs de status**.

🔗 **[Acessar Simulação ao Vivo no Wokwi](https://wokwi.com/projects/473456253416728577)**

### Como testar na simulação:
1. Inicie a execução do simulador no navegador.
2. Clique no sensor DS18B20 no diagrama para abrir o controle de temperatura simulada.
3. Suba a temperatura acima de 37.5°C e depois 38.5°C (já considerando o offset de calibração +1.57°C aplicado no firmware) para ver os **LEDs indicadores** escalarem verde → amarelo → vermelho.
4. Abra o *Serial Monitor* para acompanhar as leituras bruta/calibrada e o status de estabilização (`estabilizando...` / `ESTAVEL`) em tempo real.

> Esta simulação não inclui WiFi, MQTT nem publicação de dados. É um teste isolado da lógica de calibração/estabilização do DS18B20 e do acionamento dos LEDs, desacoplado do SpO2. O fluxo completo roda no ESP32 físico.

---

## Stack Tecnológico

* **Firmware:** C++ (PlatformIO), bibliotecas DallasTemperature e MAX30105.
* **Back-End:** Java 17, Spring Boot 3.2.4, Spring Data JPA, Spring Integration MQTT.
* **Inteligência Artificial:** Python, FastAPI, Scikit-Learn (Random Forest).
* **Base de Dados:** PostgreSQL 15.
* **DevOps:** Docker e Docker Compose.

---

## Como Executar o Projeto?

A infraestrutura está conteinerizada, garantindo execução em qualquer ambiente.

### 1. Preparação (Firmware)
* Altere o ficheiro `firmware/config.example.h` para `config.h`.
* Insera as credenciais da rede Wi-Fi e o IP da máquina onde o servidor Docker será executado.

### 2. Subir a Infraestrutura (Docker)
Na raiz do projeto, execute:
```bash
docker compose up --build -d
```

Este comando irá inicializar 5 containers: 
**iomt_postgres, iomt_fog_broker, iomt_ml_api, iomt_backend_api, iomt_frontend_dashboard**.

### 3. Acesso
Acesse ao Dashboard em: http://localhost

### Avaliação de risco
A cada 30 s o backend avalia a média das leituras válidas de cada paciente e grava na última leitura:
- `riskLevel`: nível previsto (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`);
- `riskScore`: **gravidade** em [0, 1], a média dos pesos dos níveis (0, ⅓, ⅔, 1) ponderada pelas probabilidades do modelo;
- `riskConfidence`: **confiança** do modelo no nível previsto (probabilidade da classe). Fica nulo quando quem avaliou foram as regras locais;
- `riskSource`: `ML_MODEL` ou `LOCAL_RULES` (fallback quando o ml-api está indisponível).
