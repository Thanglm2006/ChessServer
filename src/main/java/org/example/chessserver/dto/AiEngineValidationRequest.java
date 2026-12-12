package org.example.chessserver.dto;

import lombok.Data;

@Data
public class AiEngineValidationRequest {
    private String engine;
    private String aiModel;
}
