# ============================================================
# Builder
# ============================================================
FROM golang:1.25 AS builder

RUN apt-get update && apt-get install -y \
    gcc \
    libsqlite3-dev

WORKDIR /app

COPY go.mod go.sum main.go ./

RUN CGO_ENABLED=1 GOOS=linux go build -ldflags="-w -s" -o admin-notify-service .

# ============================================================
# Runtime
# ============================================================
FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y \
    ca-certificates \
    libsqlite3-0 \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=builder /app/admin-notify-service .

# ملحوظة: عمداً مفيش COPY لـ bot_session.db / bot_data.json هنا.
# الملفين دول فيهم بيانات جلسة واتساب حساسة، فالأفضل إنهم يتحطوا في
# الـ image كـ volume وقت التشغيل (-v) مش يتلزقوا جوه الـ image نفسه.
# ده بيخليك كمان تقدر تحدّث الجلسة من غير ما تعمل rebuild.
#
# شغّل الحاوية كده مثلاً:
#   docker run -d --name admin-notify \
#     -v $(pwd)/data:/app/data \
#     admin-notify-service
#
# لازم يكون في مجلد ./data على الجهاز بتاعك:
#   ./data/bot_session.db   → نسخة من session.sqlite3 (أو bot_session.db
#                             لو البوت الأصلي شغّال ومنشئه بالفعل)
#   ./data/bot_data.json    → نفس ملف بيانات البوت (لو موجود، هيتقرا
#                             ويتحدث فيه؛ لو مش موجود هيتعمل تلقائي)

CMD ["./admin-notify-service"]
