# ComfyUI + the studio custom nodes. Models are mounted at runtime, never baked in.
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime

ARG COMFYUI_REF=master
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/comfyanonymous/ComfyUI /opt/ComfyUI \
    && cd /opt/ComfyUI && git checkout "$COMFYUI_REF" \
    && pip install --no-cache-dir -r requirements.txt

COPY comfy_nodes/studio_nodes /opt/ComfyUI/custom_nodes/studio_nodes

WORKDIR /opt/ComfyUI
EXPOSE 8188
CMD ["python", "main.py", "--listen", "0.0.0.0", "--port", "8188"]
