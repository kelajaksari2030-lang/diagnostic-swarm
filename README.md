# Diagnostic Swarm

Ruxsat berilgan kod bazasi yoki konfiguratsiyadagi real xatolarni dalillar bilan topish uchun agentlar to‘plami.

- **6 ta birlashtirilgan agent** — har biri bitta sohani to‘liq ko‘radi. Faqat o‘qish, hech narsa o‘zgartirmaydi.
- **51-agent** — topilmalarni mustaqil tekshiradi va foydalanuvchi ruxsat bergan bo‘lsa tuzatadi.
- **52-agent** — faqat agentlar holatini cheklangan kuzatadi, kerak bo‘lsa bir marta eslatma beradi.

## Tuzilma

```
SKILL.md                   # Asosiy yo‘riqnoma (skill)
prompts/worker.md          # Tekshiruvchi agent uchun umumiy topshiriq va natija formati
prompts/coordinator-51.md  # 51-agent uchun topshiriq
prompts/monitor-52.md      # 52-agent uchun topshiriq
agents/roles.json          # 6 ta birlashtirilgan agent: id, soha, nom
agents/roles-50.json       # Asl 50 ta tor rol (ixtiyoriy, mos yozuv uchun)
schema/result.schema.json  # Natija formati (JSON Schema)
scripts/orchestrator.py    # Partiyalab ishga tushirish va birlashtirish
```

## Qanday ishlatiladi

1. Skill sifatida `SKILL.md` faylini o‘rnating.
2. Har bir agentga `agents/roles.json` dagi sohasi va ko‘riladigan papkalarni bering, `prompts/worker.md` ni qo‘shing.
3. Agentlarni partiyalab ishga tushiring. 6 ta agent ishlamagan bo‘lsa, shunday deb yozing.
4. Barcha natijalarni `prompts/coordinator-51.md` bilan 51-agentga bering.
5. 51-agent tasdiqlangan topilmalarni taklif qiladi va tuzatish uchun alohida ruxsat so‘raydi.

## 6 ta birlashtirilgan agent

Asl 50 ta tor rol 6 ta keng agentga birlashtirildi: har bir soha uchun bitta agent. Har bir agent nomida qaysi eski rollarni qamrab olishi yozilgan. Bu son emas, sifatga urg‘u beradi: kamroq agent, lekin har biri sohasini to‘liq ko‘radi.

- 1 — Arxitektura va ma’lumotlar oqimi
- 2 — Xavfsiz kod va maxfiylik ko‘rigi
- 3 — Barqarorlik va kuzatuvchanlik
- 4 — Build, test va foydalanuvchi interfeysi
- 5 — Ishlash samaradorligi va fon vazifalari
- 6 — Infratuzilma, moslik va yakuniy amaliyot

Orchestrator standart bo‘yicha shu 6 ta agentni oladi, ya’ni bitta partiya yetarli. Asl 50 ta rol kerak bo‘lsa: `--roles agents/roles-50.json`. `SKILL.md` dagi 50 ta vazifaning batafsil tavsifi agentlarga qo‘shimcha yo‘riqnoma sifatida ishlatiladi.

## Orchestrator

`scripts/orchestrator.py` agentlarni partiyalarga bo‘ladi, har partiya uchun prompt tayyorlaydi, sizning runneringizni chaqiradi va natijalarni tekshirib birlashtiradi. Faqat Python 3.10+ kerak, qo‘shimcha paket kerak emas.

```bash
# 1. Faqat promptlarni tayyorlash (runner chaqirilmaydi)
python3 scripts/orchestrator.py --dry-run --scope "src/, Dockerfile" --symptom "login da 500 xato"

# 2. Agentni ishga tushirish
python3 scripts/orchestrator.py --scope "src/" --symptom "sekin javob" \
  --runner 'my-agent-cli run --prompt {prompt_file} --out {out_file}' --timeout 600

# 3. Tayyor natijalarni qayta birlashtirish
python3 scripts/orchestrator.py --merge-only results/swarm-20261218-120000
```

Runner buyrug‘ida uchraydigan joy egallovchilar:

| Joy egallovchi | Ma’nosi |
|---|---|
| `{prompt_file}` | partiya uchun tayyorlangan prompt fayli |
| `{out_file}` | agent yozadigan JSON natija fayli |
| `{batch_dir}` | partiya papkasi |
| `{batch_id}` | partiya nomi (`batch-01`) |

Asosiy parametrlar:

| Parametr | Vazifasi |
|---|---|
| `--batch-size N` | bir partiyadagi agent soni (default 10) |
| `--ids 1,2,5-10` | faqat tanlangan agentlar |
| `--area "..."` | soha nomi bo‘yicha filtr (bir necha marta beriladi) |
| `--roles FAYL` | boshqa rollar fayli, masalan `agents/roles-50.json` |
| `--timeout S` | bitta partiya uchun vaqt chegarasi, sekund (default 600) |
| `--out PAPKA` | natija papkasi (default `results`) |
| `--run-dir PAPKA` | aniq run papkasi |
| `--dry-run` | faqat promptlarni tayyorlaydi |
| `--merge-only PAPKA` | mavjud runni qayta birlashtiradi |

Natija `results/swarm-<vaqt>/` papkasida bo‘ladi:

```
merged.json          # barcha topilmalar va partiyalar holati
summary.md           # qisqa jadval
batches/batch-01/
  prompt.md          # agentga berilgan topshiriq
  roles.json         # shu partiyadagi rollar
  out.json           # agent yozgan natija
  stdout.log, stderr.log
```

Agar partiya yiqilsa (runner xatosi, buzuq JSON yoki sxemaga mos emaslik), skript uni `failed`, `missing` yoki `invalid` deb belgilaydi va exit code 1 qaytaradi. Sxemaga mos bo‘lmagan natija birlashtirilmaydi.

## JSON natija sxemasi

Har bir agent yoki partiya bitta JSON obyekt yozadi. Sxema: `schema/result.schema.json` (JSON Schema, 2020-12).

Majburiy: `schema_version` (`"1.0"`) va `findings` ro‘yxati. Har bir topilmada quyidagilar bo‘lishi shart:

- `id` — topilma raqami, masalan `A12-1`
- `title` — qisqa nom
- `severity` — `Critical`, `High`, `Medium` yoki `Low`
- `confidence` — `high`, `medium` yoki `low`
- `evidence` — kamida bitta kotirovka: `file` va ixtiyoriy `line`, `excerpt`, `note`
- `trigger`, `expected_behavior`, `actual_behavior`, `impact`, `verification`, `recommendation` — bo‘sh bo‘lmagan matn

Ixtiyoriy: `agent_id`, `area`, `scope`, `generated_at`, `summary`, `not_checked` (tekshirilmagan joylar va sababi).

Misol:

```json
{
  "schema_version": "1.0",
  "agent_id": 2,
  "area": "Xavfsiz kod va maxfiylik ko‘rigi",
  "scope": "src/",
  "summary": "2-4 gap xulosa",
  "findings": [
    {
      "id": "A2-1",
      "title": "Token tekshirilmaydi",
      "severity": "High",
      "confidence": "high",
      "evidence": [{ "file": "src/auth.py", "line": 12 }],
      "trigger": "har bir so‘rov",
      "expected_behavior": "401 qaytariladi",
      "actual_behavior": "200 qaytariladi",
      "impact": "ruxsatsiz kirish",
      "verification": "unit test bilan tekshirish",
      "recommendation": "token tekshiruvini qo‘shish"
    }
  ],
  "not_checked": [{ "item": "deploy skriptlari", "reason": "ruxsat berilmagan" }]
}
```

Topilma bo‘lmasa, `"findings": []` yoziladi va sababi `not_checked` yoki `summary` da ko‘rsatiladi.

51-agent qo‘shadigan maydonlar: `status` (`new`, `confirmed`, `rejected`, `duplicate`) va `duplicate_of`. Orchestrator bir xil fayl va bir xil sarlavhali topilmalarni `duplicate` deb belgilaydi.

`jsonschema` paketi o‘rnatilgan bo‘lsa, skript tekshiruvni to‘liq sxema bo‘yicha bajaradi. Bo‘lmasa, oddiy ichki tekshiruv ishlaydi.

## Qoidalar

- Standart rejim — faqat o‘qish va diagnostika.
- Kod tuzatish faqat aniq ruxsatdan keyin va faqat tasdiqlangan topilmalar doirasida.
- Exploit yozilmaydi va ishga tushirilmaydi. Xavfsizlik — statik tahlil.
- Maxfiy qiymatlar hisobotga chiqmaydi.
