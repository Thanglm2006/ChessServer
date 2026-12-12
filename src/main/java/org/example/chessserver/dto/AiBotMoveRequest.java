package org.example.chessserver.dto;

import lombok.Data;

@Data
public class AiBotMoveRequest {
    private String fen;
    private String aiModel;
    private String engine;
    private Integer difficulty;
}
