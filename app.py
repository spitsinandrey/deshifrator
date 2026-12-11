import streamlit as st
import requests
import jwt
import time
import base64
from io import BytesIO
import docx

st.set_page_config(page_title="Расшифровка архивных документов", page_icon="📜", layout="wide")
st.title("📜 Расшифровка архивных документов")

# --- ПОЛУЧЕНИЕ ТОКЕНА ИЗ SECRETS ---
def get_iam_token():
    try:
        # 1. Читаем ключ и убираем возможные кавычки, которые могли попасть в строку
        raw_key = st.secrets["YANDEX_IAM_KEY"].replace('"', '').replace("'", "")
        
        # 2. Заменяем текстовые \n на реальные переносы строк
        private_key = raw_key.replace("\\n", "\n").strip()
        
        # 3. Проверяем, что ключ начинается и заканчивается правильными маркерами
        if not private_key.startswith("-----BEGIN PRIVATE KEY-----"):
            return "Ошибка: Ключ не начинается с -----BEGIN PRIVATE KEY-----"
        if not private_key.endswith("-----END PRIVATE KEY-----"):
            return "Ошибка: Ключ не заканчивается на -----END PRIVATE KEY-----"
        
        # Данные сервисного аккаунта (проверьте, что они совпадают с вашим JSON)
        service_account_id = "aje0bta81d1sm41o5b20a" 
        key_id = "ajecll4f8bt7u8lks5gu" 
        
        now = int(time.time())
        payload = {
            "aud": "https://iam.api.cloud.yandex.net/iam/v1/tokens",
            "iss": service_account_id,
            "iat": now,
            "exp": now + 3600
        }
        
        # Создаем JWT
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
        
    encoded_image = base64.b64encode(image_bytes).decode('utf-8')
    
    url = "https://ocr.api.cloud.yandex.net/ocr/v1/recognizeText"
    headers = {
        "Authorization": f"Bearer {iam_token}",
        "Content-Type": "application/json"
    }
    
    # ИСПРАВЛЕНИЕ: правильные имена моделей Yandex Vision OCR
    # Для печатного текста используется "page", для рукописного "handwritten"
    model = "handwritten" if model_type == "handwritten" else "page"
    
    payload = {
        "mimeType": "image",
        "languageCodes": ["ru", "en"],
        "model": model,
        "content": encoded_image
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=120)
        if response.status_code == 400:
            return f"Ошибка 400 (детали): {response.text}"
        response.raise_for_status()
        result = response.json()
        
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
    
    doc_type = st.radio("Тип текста:", ["Рукописный (метрики, ревизские сказки)", "Печатный (книги, справки)"])
    model = "handwritten" if "Рукописный" in doc_type else "printed"
    
    if st.button("🔍 Распознать текст"):
        with st.spinner("Отправляю в Yandex Vision..."):
            token = get_iam_token()
            if "Ошибка" in str(token):
                st.error(token)
            else:
                img_bytes = uploaded_file.getvalue()
                result_text = recognize_text(img_bytes, model, token)
                
                if "Ошибка" not in result_text:
                    st.success("Текст успешно распознан!")
                    st.text_area("Результат:", value=result_text, height=400)
                    
                    # Кнопка скачивания в Word
                    doc = docx.Document()
                    doc.add_heading('Расшифровка документа', 0)
                    doc.add_paragraph(result_text)
                    buffer = BytesIO()
                    doc.save(buffer)
                    buffer.seek(0)
                    st.download_button("📥 Скачать в Word (.docx)", data=buffer, file_name="raspoznanny_text.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                else:
                    st.error(result_text)
