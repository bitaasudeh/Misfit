FROM python:3.11-slim
RUN pip install --no-cache-dir numpy pillow pyaes chameleon six pandas scikit-learn joblib opencv-python-headless boto3
ENV AWS_DEFAULT_REGION=us-east-1
COPY . /srv
WORKDIR /srv
