#!/usr/bin/env python3
import requests
import os
import time
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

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
AI_DIFFICULTY = int(os.getenv("CHESS_AI_DIFFICULTY", "3"))
MAX_CONCURRENT_GAMES = max(1, int(os.getenv("CHESS_MAX_CONCURRENT_GAMES", "4")))
REQUEST_TIMEOUT = 15
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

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


def simulate_pairing(pairing, bot_token_by_name, admin_headers):
    pairing_id = pairing["pairingId"]
    white_name = pairing["whitePlayerName"]
    black_name = pairing["blackPlayerName"]

    print(
        f"\nPlaying pairing {pairing_id}: [White] {white_name} (expert) "
        f"vs [Black] {black_name} (expert)"
    )

    fen = START_FEN
    moves_history = []
    san_history = []
    is_game_over = False
    game_result = None

    def publish_live_state(cur_fen, cur_move="", cur_eval=None):
        live_payload = {
            "fen": cur_fen,
            "lastMove": cur_move,
            "history": san_history,
            "moves": [
                {
                    "moveNumber": move["moveNumber"],
                    "sanMove": move["sanMove"],
                    "evaluation": move["evaluation"],
                }
                for move in moves_history
            ],
            "evaluation": cur_eval,
            "whiteLabel": "expert",
            "blackLabel": "expert",
        }
        try:
            requests.post(
                f"{API_BASE}/admin/pairings/{pairing_id}/live-state",
                json=live_payload,
                headers=admin_headers,
                timeout=3,
            )
        except requests.RequestException:
            pass

    publish_live_state(fen)

    while not is_game_over and len(moves_history) < 60:
        is_white_turn = " w " in fen
        current_player = white_name if is_white_turn else black_name
        payload = {
            "fen": fen,
            "aiModel": None,
            "engine": "expert",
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
                f"Pairing {pairing_id}: expert bot-move failed "
                f"({move_res.status_code}): {move_res.text}"
            )

        move_data = move_res.json()
        san_move = move_data.get("ai_move_san")
        new_fen = move_data.get("fen")
        is_game_over = move_data.get("is_game_over", False)
        if not san_move or not new_fen:
            raise RuntimeError(f"Pairing {pairing_id}: backend returned an incomplete move")
        if is_game_over:
            game_result = move_data.get("result")

        evaluation = move_data.get("evaluation")
        if evaluation is None:
            evaluation = 0.0
        moves_history.append({
            "moveNumber": (len(moves_history) // 2) + 1,
            "sanMove": san_move,
            "fenAfterMove": new_fen,
            "evaluation": evaluation,
        })
        san_history.append(san_move)
        publish_live_state(new_fen, san_move, evaluation)
        fen = new_fen

    if is_game_over and game_result in {"1-0", "0-1", "1/2-1/2"}:
        final_result = game_result
    elif len(moves_history) >= 60:
        final_result = "1/2-1/2"
    else:
        raise RuntimeError(f"Pairing {pairing_id}: game ended without a valid result")

    pgn_parts = []
    for index, move in enumerate(moves_history):
        if index % 2 == 0:
            pgn_parts.append(f"{move['moveNumber']}. {move['sanMove']}")
        else:
            pgn_parts.append(move["sanMove"])

    submit_payload = {
        "result": final_result,
        "pgnData": " ".join(pgn_parts),
        "moves": moves_history,
    }
    print(f"Pairing {pairing_id} completed in {len(moves_history)} plies: {final_result}")
    return pairing_id, submit_payload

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
        
    print(f"\nBoth players use the expert engine; concurrent games: {MAX_CONCURRENT_GAMES}")
        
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
        
        pending_pairings = []
        for pairing_index, pairing in enumerate(pairings):
            pairing_id = pairing["pairingId"]
            white_name = pairing["whitePlayerName"]
            black_name = pairing["blackPlayerName"]
            if pairing.get("isBye") or black_name == "BYE" or white_name == "BYE":
                print(f"Pairing {pairing_id}: {white_name} gets a BYE.")
                continue
            if pairing.get("result") is not None:
                print(f"Pairing {pairing_id} already has result {pairing['result']}, skipping.")
                continue
            pending_pairings.append((pairing_index, pairing))

        if not pending_pairings:
            continue

        worker_count = min(MAX_CONCURRENT_GAMES, len(pending_pairings))
        print(f"Running {len(pending_pairings)} pairings with {worker_count} workers.")
        completed_games = []
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = []
            for _, pairing in pending_pairings:
                futures.append(executor.submit(
                    simulate_pairing,
                    pairing,
                    bot_token_by_name,
                    admin_headers,
                ))
            for future in as_completed(futures):
                completed_games.append(future.result())

        # Commit results one at a time so only the final result advances the round.
        for pairing_id, submit_payload in completed_games:
            submit_res = requests.post(
                f"{API_BASE}/admin/pairings/{pairing_id}/complete-game",
                json=submit_payload,
                headers=admin_headers,
                timeout=REQUEST_TIMEOUT,
            )
            if submit_res.status_code != 200:
                raise RuntimeError(
                    f"Pairing {pairing_id}: failed to submit game "
                    f"({submit_res.status_code}): {submit_res.text}"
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

