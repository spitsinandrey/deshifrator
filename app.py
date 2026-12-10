import streamlit as st
import requests
import jwt
import time
import base64
from io import BytesIO
import docx

# --- НАСТРОЙКА ДИЗАЙНА ---
st.set_page_config(page_title="Расшифровка архивных документов", page_icon="📜", layout="wide")
st.markdown("""
    <style>
    .stApp { background-color: #fdfbf7; } /* Теплый бумажный фон */
    h1, h2, h3 { color: #4a3b32; }
    .stButton>button { background-color: #e8dbce; color: #4a3b32; border-radius: 8px; }
    .stButton>button:hover { background-color: #d6c5b3; }
    </style>
    """, unsafe_allow_html=True)

st.title("📜 Расшифровка архивных документов")
st.caption("Загрузите фотографию или скан рукописного/печатного документа, и ИИ распознает текст.")

# --- ПОЛУЧЕНИЕ ТОКЕНА YANDEX ---
def get_iam_token():
    try:
        # Получаем ключ из секретов
        raw_key = st.secrets["YANDEX_IAM_KEY"]
        
        # 1. Убираем возможные кавычки, которые могли попасть в строку
        clean_key = raw_key.replace('"', '').replace("'", "")
        
        # 2. Заменяем текстовые \n на реальные переносы строк
        private_key = clean_key.replace("\\n", "\n").strip()
        
        # 3. Проверяем, что ключ начинается и заканчивается правильными маркерами
        if not private_key.startswith("-----BEGIN PRIVATE KEY-----"):
            return "Ошибка: Ключ не начинается с -----BEGIN PRIVATE KEY-----"
        if not private_key.endswith("-----END PRIVATE KEY-----"):
            return "Ошибка: Ключ не заканчивается на -----END PRIVATE KEY-----"
        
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
def recognize_text(image_bytes, model_type):
    iam_token = get_iam_token()
    if not iam_token or "Ошибка" in str(iam_token):
        return iam_token
        
    folder_id = st.secrets["YANDEX_FOLDER_ID"]
    encoded_image = base64.b64encode(image_bytes).decode('utf-8')
    
    url = "https://ocr.api.cloud.yandex.net/ocr/v1/recognizeText"
    
    # ГЛАВНОЕ ИСПРАВЛЕНИЕ: Принудительно кодируем заголовок в байты (UTF-8)
    # Это обходит проблему с latin-1 в requests
    auth_header = f"Bearer {iam_token}".encode('utf-8')
    
    headers = {
        "Authorization": auth_header, # <-- Передаем байты, а не строку
        "x-folder-id": folder_id,
        "Content-Type": "application/json"
    }
    
    payload = {
        "mimeType": "image",
        "languageCodes": ["ru", "en"],
        "model": model_type,
        "content": encoded_image
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=120)
        response.raise_for_status()
        result = response.json()
        
        # Собираем текст
        # Упрощенный способ (часто работает лучше для рукописей)
        if 'fullText' in result['result']['textAnnotation']:
            return result['result']['textAnnotation']['fullText']
            
        # Резервный способ (по блокам)
        full_text = ""
        for block in result['result']['textAnnotation']['blocks']:
            for line in block['lines']:
                for word in line['words']:
                    full_text += word['text'] + " "
                full_text += "\n"
        return full_text.strip()
    except Exception as e:
        return f"Ошибка распознавания: {e}"

# --- ЭКСПОРТ В WORD ---
def create_docx(text):
    doc = docx.Document()
    doc.add_heading('Расшифровка документа', 0)
    doc.add_paragraph(text)
    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer

# --- ИНТЕРФЕЙС ---
uploaded_file = st.file_uploader("Загрузите изображение (JPG, PNG)", type=["jpg", "jpeg", "png", "tiff"])

if uploaded_file is not None:
    # Показываем картинку
    st.image(uploaded_file, caption="Загруженный документ", use_container_width=True)
    
    # Настройки распознавания
    col1, col2 = st.columns(2)
    with col1:
        doc_type = st.radio("Тип текста:", ["Рукописный (метрики, ревизские сказки)", "Печатный (книги, справки)"])
        model = "handwritten" if "Рукописный" in doc_type else "printed"
        
    if st.button("🔍 Распознать текст"):
        with st.spinner("Отправляю в Yandex Vision... Это может занять до 30 секунд."):
            img_bytes = uploaded_file.getvalue()
            result_text = recognize_text(img_bytes, model)
            
            if "Ошибка" not in result_text:
                st.success("Текст успешно распознан!")
                st.text_area("Результат:", value=result_text, height=400)
                
                # Кнопки сохранения
                docx_buffer = create_docx(result_text)
                st.download_button(
                    label="📥 Скачать в Word (.docx)",
                    data=docx_buffer,
                    file_name="raspoznanny_text.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                )
            else:
                st.error(result_text)
