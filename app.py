import streamlit as st
import requests
import jwt
import time
import base64
import json
from io import BytesIO
import docx

# --- НАСТРОЙКА ДИЗАЙНА ---
st.set_page_config(page_title="Расшифровка архивных документов", page_icon="📜", layout="wide")
st.title("📜 Расшифровка архивных документов")

# --- ЗАГРУЗКА JSON-КЛЮЧА ---
st.sidebar.header("🔑 Настройки доступа")
uploaded_json = st.sidebar.file_uploader("Загрузите JSON-файл с ключом (authorized key)", type=["json"])

def get_iam_token(uploaded_json_file):
    if uploaded_json_file is None:
        return "Ошибка: Загрузите JSON-файл с ключом в боковой панели."
    
    try:
        # Читаем JSON напрямую
        key_data = json.load(uploaded_json_file)
        private_key = key_data["private_key"]
        key_id = key_data["id"]
        service_account_id = key_data["service_account_id"]
        
        # Формируем JWT
        now = int(time.time())
        payload = {
            "aud": "https://iam.api.cloud.yandex.net/iam/v1/tokens",
            "iss": service_account_id,
            "iat": now,
            "exp": now + 3600
        }
        encoded_token = jwt.encode(payload, private_key, algorithm='PS256', headers={'kid': key_id})
        
        # Обмениваем на IAM-токен
        url = "https://iam.api.cloud.yandex.net/iam/v1/tokens"
        resp = requests.post(url, json={"jwt": encoded_token})
        resp.raise_for_status()
        return resp.json()["iamToken"]
    except Exception as e:
        return f"Ошибка токена: {e}"

# --- РАСПОЗНАВАНИЕ ---
def recognize_text(image_bytes, model_type, iam_token):
    if "Ошибка" in str(iam_token):
        return iam_token
        
    # Кодируем картинку в Base64 (строка)
    encoded_image = base64.b64encode(image_bytes).decode('utf-8')
    
    url = "https://ocr.api.cloud.yandex.net/ocr/v1/recognizeText"
    
    # Для IAM-токена x-folder-id НЕ нужен (он нужен только для API-ключа)
    headers = {
        "Authorization": f"Bearer {iam_token}",
        "Content-Type": "application/json"
    }
    
    # Формат строго по документации Yandex Vision
    payload = {
        "mimeType": "image",
        "languageCodes": ["ru", "en"],
        "model": model_type,
        "content": encoded_image
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=120)
        # Если ошибка 400 - выводим текст ответа от Яндекса, чтобы понять причину
        if response.status_code == 400:
            return f"Ошибка 400 (детали): {response.text}"
            
        response.raise_for_status()
        result = response.json()
        
        # Парсим результат
        if 'fullText' in result.get('result', {}).get('textAnnotation', {}):
            return result['result']['textAnnotation']['fullText']
            
        full_text = ""
        for block in result['result']['textAnnotation']['blocks']:
            for line in block['lines']:
                for word in line['words']:
                    full_text += word['text'] + " "
                full_text += "\n"
        return full_text.strip()
    except Exception as e:
        return f"Ошибка распознавания: {e}"

# --- ИНТЕРФЕЙС ---
uploaded_file = st.file_uploader("Загрузите изображение (JPG, PNG)", type=["jpg", "jpeg", "png", "tiff"])

if uploaded_file is not None:
    st.image(uploaded_file, caption="Загруженный документ", use_container_width=True)
    
    doc_type = st.radio("Тип текста:", ["Рукописный", "Печатный"])
    model = "handwritten" if doc_type == "Рукописный" else "printed"
    
    if st.button("🔍 Распознать текст"):
        if uploaded_json is None:
            st.error("Пожалуйста, загрузите JSON-файл с ключом в боковой панели слева.")
        else:
            with st.spinner("Отправляю в Yandex Vision..."):
                # Получаем токен
                token = get_iam_token(uploaded_json)
                
                if "Ошибка" in str(token):
                    st.error(token)
                else:
                    img_bytes = uploaded_file.getvalue()
                    result_text = recognize_text(img_bytes, model, token)
                    
                    if "Ошибка" not in result_text:
                        st.success("Текст успешно распознан!")
                        st.text_area("Результат:", value=result_text, height=400)
                    else:
                        st.error(result_text)
