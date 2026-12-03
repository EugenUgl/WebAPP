import os
import logging

from flask import Flask, request, Response
import requests

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# Адреса внутренних сервисов.
# В Docker Compose подставляются имена контейнеров, в .NET Aspire — реальные
# адреса, которые AppHost передаёт через переменные окружения.
AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://auth-backend:5000")
FRONTEND_SERVICE_URL = os.environ.get("FRONTEND_SERVICE_URL", "http://frontend-service:5000")
FEED_SERVICE_URL = os.environ.get("FEED_SERVICE_URL", "http://feed-service:5000")
PROFILE_SERVICE_URL = os.environ.get("PROFILE_SERVICE_URL", "http://user-profile-service:5000")
BOOKS_SERVICE_URL = os.environ.get("BOOKS_SERVICE_URL", "http://books-service:5000")


def _is_profile_path(path: str) -> bool:
    return path in ("dashboard", "logout", "users") or path.startswith("users/")


@app.route('/', defaults={'path': ''}, methods=['GET', 'POST', 'PUT', 'DELETE'])
@app.route('/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE'])
def proxy(path):
    # --- ЛОГИКА РОУТИНГА ---
    if path == '':
        url = f"{FRONTEND_SERVICE_URL}/"
    # Внутренние ответы сервисов снаружи не отдаются.
    elif path == 'internal' or path.startswith('internal/'):
        return "<h1>404 Not Found</h1>", 404
    elif path == 'feed' or path.startswith('feed/'):
        url = f"{FEED_SERVICE_URL}/{path}"
    elif path == 'books' or path.startswith('books/'):
        url = f"{BOOKS_SERVICE_URL}/{path}"
    elif _is_profile_path(path):
        url = f"{PROFILE_SERVICE_URL}/{path}"
    # login, register и прочие пути авторизации
    else:
        url = f"{AUTH_SERVICE_URL}/{path}"
    
    headers = {key: value for key, value in request.headers if key.lower() != 'host'}
    
    try:
        response = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            cookies=request.cookies,
            allow_redirects=False
        )
        
        proxy_response = Response(response.content, response.status_code)
        current_gateway_host = request.host  

        for key, value in response.headers.items():
            if key.lower() not in ['content-length', 'connection', 'transfer-encoding']:
                if key.lower() == 'location':
                    value = value.replace(AUTH_SERVICE_URL, f"http://{current_gateway_host}")
                    value = value.replace(FRONTEND_SERVICE_URL, f"http://{current_gateway_host}")
                    value = value.replace(FEED_SERVICE_URL, f"http://{current_gateway_host}")
                    value = value.replace(PROFILE_SERVICE_URL, f"http://{current_gateway_host}")
                    value = value.replace(BOOKS_SERVICE_URL, f"http://{current_gateway_host}")
                proxy_response.headers[key] = value
                
        return proxy_response

    except requests.exceptions.ConnectionError:
        return "<h1>Error 502: Bad Gateway. Один из внутренних сервисов недоступен.</h1>", 502

if __name__ == '__main__':
    port = int(os.environ.get("PORT", "80"))
    app.run(host='0.0.0.0', port=port)
