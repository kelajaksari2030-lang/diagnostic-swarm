# Diagnostic Swarm

Ruxsat berilgan kod bazasi yoki konfiguratsiyadagi real xatolarni dalillar bilan topish uchun agentlar to‘plami.

- **1–50 agent** — 50 ta mustaqil, ixtisoslashgan tekshiruvchi. Faqat o‘qish, hech narsa o‘zgartirmaydi.
- **51-agent** — topilmalarni mustaqil tekshiradi va foydalanuvchi ruxsat bergan bo‘lsa tuzatadi.
- **52-agent** — faqat agentlar holatini cheklangan kuzatadi, kerak bo‘lsa bir marta eslatma beradi.

## Tuzilma

```
SKILL.md               # Asosiy yo‘riqnoma (skill)
prompts/worker.md      # 1–50 agent uchun umumiy topshiriq va natija formati
prompts/coordinator-51.md  # 51-agent uchun topshiriq
prompts/monitor-52.md  # 52-agent uchun topshiriq
agents/roles.json      # 50 ta rol: id, nom, soha
```

## Qanday ishlatiladi

1. Skill sifatida `SKILL.md` faylini o‘rnating.
2. Har bir rolga `agents/roles.json` dagi sohasi va ko‘riladigan papkalarni bering, `prompts/worker.md` ni qo‘shing.
3. Platforma limiti qancha bo‘lsa, shuncha agentni partiyalab ishga tushiring. 50 ta agent ishlamagan bo‘lsa, shunday deb yozing.
4. Barcha natijalarni `prompts/coordinator-51.md` bilan 51-agentga bering.
5. 51-agent tasdiqlangan topilmalarni taklif qiladi va tuzatish uchun alohida ruxsat so‘raydi.

## Qoidalar

- Standart rejim — faqat o‘qish va diagnostika.
- Kod tuzatish faqat aniq ruxsatdan keyin va faqat tasdiqlangan topilmalar doirasida.
- Exploit yozilmaydi va ishga tushirilmaydi. Xavfsizlik — statik tahlil.
- Maxfiy qiymatlar hisobotga chiqmaydi.