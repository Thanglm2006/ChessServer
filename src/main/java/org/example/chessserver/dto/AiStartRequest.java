package org.example.chessserver.dto;

import lombok.Data;

@Data
public class AiStartRequest {
    private String aiModel;
    private String engine;
    private Integer difficulty;
    private String playerColor; // "WHITE" or "BLACK"
}
