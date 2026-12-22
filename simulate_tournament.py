#!/usr/bin/env python3
import requests
import os
import time
import sys
import traceback

class Tee:
    def __init__(self, *files):
        self.files = files
    def write(self, obj):
        for f in self.files:
            f.write(obj)
            f.flush()
    def flush(self):
        for f in self.files:
            f.flush()


# Configuration
API_BASE = os.getenv("CHESS_API_BASE", "http://localhost:8087/api")
ADMIN_EMAIL = os.getenv("CHESS_ADMIN_EMAIL", "thanglm.24ai@vku.udn.vn")
ADMIN_PASSWORD = os.getenv("CHESS_ADMIN_PASSWORD", "Thang#2006")
SECRET_CODE = os.getenv("CHESS_ADMIN_SECRET_CODE", "ADMIN_SECRET_KEY_2026")
AI_ENGINE = os.getenv("CHESS_AI_ENGINE", "rl").lower()
AI_DIFFICULTY = int(os.getenv("CHESS_AI_DIFFICULTY", "3"))
REQUEST_TIMEOUT = 15

def create_bot_users():
    print("--- 1. Creating Bot Users ---")
    bots = []
    for i in range(1, 9):
        username = f"bot_ai_{i}"
        email = f"bot_ai_{i}@vku.udn.vn"
        password = "BotPassword#123"
        payload = {
            "username": username,
            "email": email,
            "password": password,
            "countryCode": "VN",
            "secretCode": SECRET_CODE
        }
        res = requests.post(f"{API_BASE}/auth/create-bot-user", json=payload, timeout=REQUEST_TIMEOUT)
        if res.status_code == 200:
            print(f"Created {username} successfully")
        elif "already exists" in res.text:
            print(f"{username} already exists, skipping creation")
        else:
            print(f"Failed to create {username}: {res.status_code} - {res.text}")
        bots.append({"email": email, "password": password, "username": username})
    return bots

def login_user(email, password):
    res = requests.post(f"{API_BASE}/auth/login", json={
        "email": email,
        "password": password
    }, timeout=REQUEST_TIMEOUT)
    if res.status_code == 200:
        data = res.json()
        return data.get("accessToken") or data.get("token")
    else:
        print(f"Login failed for {email}: {res.status_code} - {res.text}")
        return None

def main():
    # 1. Create bots
    bots = create_bot_users()
    
    # 2. Get tokens
    print("\n--- 2. Logging in users ---")
    admin_token = login_user(ADMIN_EMAIL, ADMIN_PASSWORD)
    if not admin_token:
        print("Failed to login admin. Exiting.")
        sys.exit(1)
    print("Admin logged in successfully.")
    
    bot_tokens = []
    bot_token_by_name = {}
    for bot in bots:
        tok = login_user(bot["email"], bot["password"])
        if tok:
            bot_tokens.append((bot["username"], tok))
            bot_token_by_name[bot["username"]] = tok
    
    if len(bot_tokens) < 8:
        print(f"Not enough bots logged in ({len(bot_tokens)}/8). Exiting.")
        sys.exit(1)
        
    # 3. Fetch AI Models
    print("\n--- 3. Fetching AI Models ---")
    if AI_ENGINE not in {"rl", "expert", "hybrid"}:
        raise RuntimeError(f"Unsupported AI engine: {AI_ENGINE}")
    models = []
    if AI_ENGINE != "expert":
        models_res = requests.get(f"{API_BASE}/ai/models", timeout=REQUEST_TIMEOUT)
        models_res.raise_for_status()
        models = [m["key"] for m in models_res.json().get("models", []) if m.get("key")]
    if AI_ENGINE in {"rl", "hybrid"} and not models:
        raise RuntimeError(f"AI engine '{AI_ENGINE}' requires a model, but /api/ai/models returned none")
    print(f"Available AI Models: {models}")
    
    # Map bot to AI model key
    bot_models = {}
    for idx, (username, _) in enumerate(bot_tokens):
        model_key = models[idx % len(models)] if models else None
        bot_models[username] = model_key
        print(f"Bot {username} will use engine: {AI_ENGINE}, model: {model_key or '(none)'}")
        
    # 4. Create Tournament
    print("\n--- 4. Creating Tournament ---")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    tourney_payload = {
        "tournamentName": "AI Swiss Masters Summer 2026",
        "description": "Simulated match-play championship between neural network checkpoints.",
        "totalRounds": 3,
        "timeControl": "10+0",
        "registrationStart": None,
        "registrationEnd": None,
        "startTime": None
    }
    create_res = requests.post(
        f"{API_BASE}/admin/tournaments",
        json=tourney_payload,
        headers=admin_headers,
        timeout=REQUEST_TIMEOUT,
    )
    if create_res.status_code != 200:
        print(f"Failed to create tournament: {create_res.status_code} - {create_res.text}")
        sys.exit(1)
        
    tournament = create_res.json()
    t_id = tournament["tournamentId"]
    print(f"Created Tournament '{tournament['tournamentName']}' with ID: {t_id}")
    
    # 5. Bots Join Tournament
    print("\n--- 5. Bots Joining Tournament ---")
    for username, tok in bot_tokens:
        join_headers = {"Authorization": f"Bearer {tok}"}
        join_res = requests.post(
            f"{API_BASE}/tournaments/{t_id}/join", headers=join_headers, timeout=REQUEST_TIMEOUT
        )
        if join_res.status_code == 200:
            print(f"Bot {username} joined tournament")
        else:
            raise RuntimeError(
                f"Bot {username} failed to join: {join_res.status_code} - {join_res.text}"
            )
            
    # 6. Admin Starts Tournament (simulated=true disables 30s lobby timeout and round break)
    print("\n--- 6. Starting Tournament ---")
    start_res = requests.post(
        f"{API_BASE}/admin/tournaments/{t_id}/start",
        params={"simulated": "true"},
        headers=admin_headers,
        timeout=REQUEST_TIMEOUT,
    )
    if start_res.status_code != 200:
        print(f"Failed to start tournament: {start_res.status_code} - {start_res.text}")
        sys.exit(1)
    print("Tournament started successfully!")

    # 7. Simulating Rounds
    for round_num in range(1, 4):
        print(f"\n=================== SIMULATING ROUND {round_num} ===================")
        # Wait for pairings to generate (round 2+ starts after the 30s Redis break)
        current_round = []
        rounds = []
        deadline = time.time() + 60
        while time.time() < deadline:
            rounds_res = requests.get(f"{API_BASE}/tournaments/{t_id}/rounds", timeout=REQUEST_TIMEOUT)
            if rounds_res.status_code == 200:
                rounds = rounds_res.json()
                current_round = [r for r in rounds if r["roundNumber"] == round_num]
                if current_round:
                    break
            time.sleep(2)

        if not current_round:
            print(f"Could not find round {round_num} after waiting. Last response: {rounds}")
            break
            
        round_id = current_round[0]["roundId"]
        
        # Get pairings
        pairings_res = requests.get(
            f"{API_BASE}/tournaments/{t_id}/pairings/{round_id}", timeout=REQUEST_TIMEOUT
        )
        pairings_res.raise_for_status()
        pairings = pairings_res.json()
        print(f"Found {len(pairings)} pairings in round {round_num}:")
        
        for p in pairings:
            p_id = p["pairingId"]
            w_name = p["whitePlayerName"]
            b_name = p["blackPlayerName"]
            is_bye = p.get("isBye", False)
            
            if is_bye or b_name == "BYE" or w_name == "BYE":
                print(f"Pairing {p_id}: {w_name} gets a BYE. Auto-scoring 1-0.")
                continue

            if p.get("result") is not None:
                print(f"Pairing {p_id}: {w_name} vs {b_name} already has result {p.get('result')}, skipping.")
                continue
                
            print(f"\nPlaying Game: [White] {w_name} vs [Black] {b_name}")
            
            # Simulate game moves between the two models
            w_model = bot_models.get(w_name)
            b_model = bot_models.get(b_name)
            
            fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
            moves_history = []
            san_history = []
            is_game_over = False
            step = 0
            
            print(f"Simulating AI play: {w_name} ({w_model}) vs {b_name} ({b_model})")
            game_result = None

            def publish_live_state(cur_fen, cur_move="", cur_eval=None):
                try:
                    live_payload = {
                        "fen": cur_fen,
                        "lastMove": cur_move,
                        "history": san_history,
                        "moves": [
                            {
                                "moveNumber": mv["moveNumber"],
                                "sanMove": mv["sanMove"],
                                "evaluation": mv["evaluation"],
                            }
                            for mv in moves_history
                        ],
                        "evaluation": cur_eval,
                        "whiteLabel": w_model,
                        "blackLabel": b_model,
                    }
                    requests.post(
                        f"{API_BASE}/admin/pairings/{p_id}/live-state",
                        json=live_payload,
                        headers=admin_headers,
                        timeout=3,
                    )
                except Exception:
                    pass

            publish_live_state(fen)
            
            while not is_game_over and step < 60:  # Limit to 60 plies to avoid long runs
                current_model = w_model if " w " in fen else b_model
                current_player = w_name if " w " in fen else b_name
                
                # Request the move through the authenticated Spring backend.
                try:
                    payload = {
                        "fen": fen,
                        "aiModel": current_model,
                        "engine": AI_ENGINE,
                        "difficulty": AI_DIFFICULTY,
                    }
                    move_res = requests.post(
                        f"{API_BASE}/ai/bot-move",
                        json=payload,
                        headers={"Authorization": f"Bearer {bot_token_by_name[current_player]}"},
                        timeout=REQUEST_TIMEOUT,
                    )
                    if move_res.status_code != 200:
                        raise RuntimeError(
                            f"Backend bot-move failed ({move_res.status_code}): {move_res.text}"
                        )
                        
                    move_data = move_res.json()
                    ai_move_san = move_data.get("ai_move_san")
                    new_fen = move_data.get("fen")
                    is_game_over = move_data.get("is_game_over", False)
                    result = move_data.get("result")
                    
                    if not ai_move_san:
                        raise RuntimeError("Backend returned an empty AI move")
                    if not new_fen:
                        raise RuntimeError("Backend returned an AI move without the resulting FEN")
                    if is_game_over:
                        game_result = result
                        
                    evaluation = move_data.get("evaluation", 0.0)
                    if evaluation is None:
                        evaluation = 0.0
                        
                    moves_history.append({
                        "moveNumber": (step // 2) + 1,
                        "sanMove": ai_move_san,
                        "fenAfterMove": new_fen,
                        "evaluation": evaluation
                    })
                    san_history.append(ai_move_san)
                    publish_live_state(new_fen, ai_move_san, evaluation)
                    
                    fen = new_fen
                    step += 1
                except Exception as e:
                    raise RuntimeError(f"Game {p_id} stopped after {step} plies: {e}") from e
            
            # Final game result
            if is_game_over and game_result in ("1-0", "0-1", "1/2-1/2"):
                final_result = game_result
            elif step >= 60:
                final_result = "1/2-1/2"  # Draw by ply limit
            else:
                raise RuntimeError(f"Game {p_id} ended without a valid result from the AI backend")
                
            # Build PGN
            pgn_parts = []
            for i, mv in enumerate(moves_history):
                if i % 2 == 0:
                    pgn_parts.append(f"{mv['moveNumber']}. {mv['sanMove']}")
                else:
                    pgn_parts.append(mv['sanMove'])
            pgn_string = " ".join(pgn_parts)
            
            print(f"Game completed in {step} steps. Result: {final_result}")
            
            # Submit pairing complete game[]
            submit_payload = {
                "result": final_result,
                "pgnData": pgn_string,
                "moves": moves_history
            }
            sub_res = requests.post(
                f"{API_BASE}/admin/pairings/{p_id}/complete-game",
                json=submit_payload,
                headers=admin_headers,
                timeout=REQUEST_TIMEOUT,
            )
            if sub_res.status_code == 200:
                print(f"Simulated game for pairing {p_id} submitted successfully!")
            else:
                raise RuntimeError(
                    f"Failed to submit game {p_id}: {sub_res.status_code} - {sub_res.text}"
                )

    print("\n--- 8. Tournament Finished Standings ---")
    standings_res = requests.get(f"{API_BASE}/tournaments/{t_id}/standings", timeout=REQUEST_TIMEOUT)
    standings_res.raise_for_status()
    standings = standings_res.json()
    for idx, st in enumerate(standings):
        print(f"Rank {idx+1}: {st['username']} - Score: {st['currentScore']} (Buchholz: {st['buchholz']}, SB: {st['sonnebornBerger']})")

if __name__ == "__main__":
    orig_stdout = sys.stdout
    orig_stderr = sys.stderr
    log_file = open("tournament_simulation.log", "w", encoding="utf-8")
    sys.stdout = Tee(orig_stdout, log_file)
    sys.stderr = Tee(orig_stderr, log_file)
    exit_code = 0
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        exit_code = 130
    except Exception:
        traceback.print_exc()
        exit_code = 1
    finally:
        sys.stdout = orig_stdout
        sys.stderr = orig_stderr
        log_file.close()
    sys.exit(exit_code)

