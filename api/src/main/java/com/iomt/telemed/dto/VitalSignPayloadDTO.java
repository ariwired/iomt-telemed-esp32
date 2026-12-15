package com.iomt.telemed.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotBlank;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class VitalSignPayloadDTO {

    @NotBlank
    @JsonProperty("paciente_id")
    private String pacienteId;

    // null quando o firmware nao tem leitura com qualidade (sem dedo no sensor, janela rejeitada
    // pelo algoritmo RF ou temperatura ainda estabilizando). Cada sinal e opcional.
    private Integer spo2;

    private Integer fc;

    private Double temp;
}