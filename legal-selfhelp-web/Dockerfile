# 构建上下文 = skill 仓库根目录(含 SKILL.md、references/ 与 legal-selfhelp-web/)
# 构建命令:docker build -f legal-selfhelp-web/Dockerfile -t legal-selfhelp-web .
FROM python:3.12-slim

WORKDIR /app

COPY legal-selfhelp-web/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY legal-selfhelp-web/app /app/app
COPY legal-selfhelp-web/web /app/web

# skill 本体(法条库与检索工具)位于仓库根目录
COPY SKILL.md /app/skill/SKILL.md
COPY references /app/skill/references

ENV SKILL_ROOT=/app/skill
ENV PORT=8000
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]