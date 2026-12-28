// 生成浏览器验收用的本地样本，不依赖个人文档或 Office。
import { mkdirSync, writeFileSync } from 'node:fs'
import { strToU8, zipSync } from 'fflate'

const dir = new URL('../output/playwright/', import.meta.url)
mkdirSync(dir, { recursive: true })
const save = (name, data) => writeFileSync(new URL(name, dir), data)
save('大纲.md', '# 课程介绍\r\n数据分析\r\n## 要求\r\n- 制作图表\r\n- 数据版本 3.14')
save('分段.txt', '一、报告\n（1）要求\n2. 标准为 2.5 米。\n\n' + '甲'.repeat(310) + '。' + '乙'.repeat(300))
save('示例.docx', zipSync({
  '[Content_Types].xml': strToU8('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'),
  '_rels/.rels': strToU8('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'),
  'word/document.xml': strToU8('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' +
    '<w:p><w:r><w:t>课程</w:t></w:r><w:r><w:t>进度</w:t></w:r></w:p>' +
    '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>第三周</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>现场调研</w:t></w:r></w:p></w:tc></w:tr></w:tbl>' +
    '<w:p><w:r><w:t>提交小结</w:t></w:r></w:p></w:body></w:document>'),
}))
// 使用非嵌入中文字体，验证打包后的 PDF.js 能从本站加载 CMap。
function pdf(pages) {
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Count ' + pages.length + ' /Kids [' + pages.map((_, i) => (5 + 2 * i) + ' 0 R').join(' ') + '] >>',
    '<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H /DescendantFonts [4 0 R] >>',
    '<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> >>',
  ]
  for (const page of pages) {
    const stream = page ? 'BT /F1 12 Tf 30 700 Td <' + Buffer.from(page, 'utf16le').swap16().toString('hex') + '> Tj ET' : ''
    objects.push('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 3 0 R >> >> /Contents ' +
      (objects.length + 2) + ' 0 R >>', '<< /Length ' + stream.length + ' >>\nstream\n' + stream + '\nendstream')
  }
  let result = '%PDF-1.4\n'
  let table = 'xref\n0 ' + (objects.length + 1) + '\n0000000000 65535 f \n'
  objects.forEach((object, i) => {
    table += String(result.length).padStart(10, '0') + ' 00000 n \n'
    result += (i + 1) + ' 0 obj\n' + object + '\nendobj\n'
  })
  return result + table + 'trailer\n<< /Root 1 0 R /Size ' + (objects.length + 1) + ' >>\nstartxref\n' + result.length + '\n%%EOF\n'
}
save('讲义.pdf', pdf(['实验说明', '', '准备量筒']))
save('无文字.pdf', pdf(['']))
save('错误.docx', '无效文件')
save('空白.txt', '  \r\n')
save('旧版.doc', '旧版')
