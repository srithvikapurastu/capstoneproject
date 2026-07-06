import httpx
import json

# Simulate the FIXED generate_plan_stream logic
user_id = 1  # simulate user.id = 1
user_id_str = f'user_{user_id}'
session_id_str = f'session_{user_id}'
adk_app_name = 'app'
adk_base_url = 'http://127.0.0.1:18081'
prompt = 'Create a simple daily wellness plan'

payload = {
    'app_name': adk_app_name,
    'user_id': user_id_str,
    'session_id': session_id_str,
    'streaming': True,
    'new_message': {'role': 'user', 'parts': [{'text': prompt}]},
    'state_delta': {'user_prompt': prompt, 'change_request': ''}
}

print('=== Simulating fixed generate_plan_stream ===')

with httpx.Client(timeout=120.0) as client:
    # Step 1: Ensure session exists
    session_url = f'{adk_base_url}/apps/{adk_app_name}/users/{user_id_str}/sessions/{session_id_str}'
    get_resp = client.get(session_url)
    print(f'Session GET: {get_resp.status_code}')
    if get_resp.status_code == 404:
        create_resp = client.post(session_url, json={})
        print(f'Session CREATE: {create_resp.status_code}')

    # Step 2: Call /run_sse
    print('Starting /run_sse stream...')
    with client.stream('POST', f'{adk_base_url}/run_sse', json=payload) as r:
        print(f'run_sse status: {r.status_code}')
        if r.status_code != 200:
            print(f'ERROR response: {r.read().decode()[:500]}')
        else:
            count = 0
            for line in r.iter_lines():
                if line:
                    raw = line.replace('data: ', '', 1) if line.startswith('data: ') else line
                    try:
                        event = json.loads(raw)
                        print(f'\n[Event #{count}] Keys: {list(event.keys())}')
                        if 'author' in event:
                            print(f'  Author: {event["author"]}')
                        if 'actions' in event:
                            print(f'  Actions: {event["actions"]}')
                        if 'interrupt_id' in event:
                            print(f'  Interrupt ID: {event["interrupt_id"]}')
                            print(f'  Message: {event.get("message")}')
                        if 'requestInput' in event or 'request_input' in event:
                            print(f'  RequestInput: {event.get("requestInput") or event.get("request_input")}')
                        if 'output' in event:
                            out = event['output']
                            if isinstance(out, dict):
                                print(f'  Output plan keys: {list(out.keys())}')
                                if 'plan_summary' in out:
                                    print(f'  Plan Summary: {out["plan_summary"]}')
                            else:
                                print(f'  Output: {str(out)[:100]}')
                    except Exception as ex:
                        print(f'  [Raw/Parse Error] {line[:200]} -- Exception: {ex}')
                    count += 1
                if count >= 40:
                    print('... stopping after 40 events')
                    break

print('=== Test complete ===')
