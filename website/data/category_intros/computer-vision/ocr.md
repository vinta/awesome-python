Use pytesseract to get plain text or word positions from a clean scan. Pick EasyOCR for signs in photos and PaddleOCR to turn a scanned table into a spreadsheet.

How to choose:

- Highlighting a word on a receipt: pytesseract
- Reading a bilingual sign: EasyOCR
- Exporting an invoice table to Excel: PaddleOCR

### pytesseract

To highlight "TOTAL" on a receipt, use [pytesseract's `image_to_data()`](https://github.com/madmaze/pytesseract#usage). Find "TOTAL" in the `text` column and use the [bounding box on the same row](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html#tsv-output).

### EasyOCR

Use EasyOCR to read a station sign in Traditional Chinese and English. Call `readtext()` on [`easyocr.Reader(['ch_tra', 'en'])`](https://www.jaided.ai/easyocr/tutorial/) to get the text and its bounding boxes.

### PaddleOCR

Pick PaddleOCR if you want to keep the items, quantities and prices on a scanned invoice in [separate columns](https://www.paddleocr.ai/latest/en/version3.x/module_usage/table_structure_recognition.html#1-overview). Run its [table recognition pipeline](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/table_recognition_v2.html#22-python-script-integration) and save the result with `save_to_xlsx()`.
