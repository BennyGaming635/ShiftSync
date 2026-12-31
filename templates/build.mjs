import path from 'node:path';
import { Workbook, SpreadsheetFile, FileBlob } from '@oai/artifact-tool';

const output = path.resolve(process.argv[2] ?? 'weekly-pay.xlsx');
const currency = process.argv[3] === 'NZD' ? 'NZD' : 'AUD';
const workbook = Workbook.create({defaultFont: 'Helvetica Neue'});
const weekly = workbook.worksheets.add('Weekly pay');
const rates = workbook.worksheets.add('Rates');
const duration = '[h]:mm';
const money = '"$"#,##0.00;("$"#,##0.00);"-"';
const dateFormat = 'dd/mm/yy';
const rateColumns = 'EFGHIJKLMN'.split('');
const weekHeaders = ['Week','Week starting','Week ending','Ordinary hrs','Saturday hrs',
  'Sunday hrs','Public holiday hrs','10pm–midnight','Midnight–6am','OT first 2h','OT after 2h',
  'OT Sunday','OT public holiday','Shifts','Tax withheld','Other deductions','Extra allowances',
  'Actual net pay','Est. net pay','Pay status','Notes'];
const rateHeaders = ['Effective week','Rate period','Loading','Ordinary','Saturday','Sunday',
  'Public holiday','10pm–midnight','Midnight–6am','OT first 2h','OT after 2h','OT Sunday',
  'OT public holiday','Laundry / shift'];

function frame(sheet, heading, last, instructions, headers) {
  sheet.showGridLines = false;
  sheet.getRange('A:A').format.columnWidth = 2;
  sheet.getRange('A2').values = [['x']];
  sheet.getRange('A2').format.font.color = '#6B7B8E';
  sheet.getRange('B2').values = [[heading]];
  sheet.getRange('B2').format.font.size = 20;
  sheet.getRange('B2').format.font.bold = true;
  sheet.getRange('B2:' + last + '2').format.borders = {bottom:{style:'thin',color:'#D4DEEB'}};
  sheet.getRange('B3').values = [[sheet.name]];
  sheet.getRange('B3').format.font.color = '#506079';
  sheet.getRange('B5').values = [[instructions]];
  sheet.getRange('B5').format.font.italic = true;
  const range = sheet.getRange('B7:' + last + '7');
  range.values = [headers];
  range.format.fill = '#18395F';
  range.format.font = {bold:true,color:'#FFFFFF',size:10};
  range.format.horizontalAlignment = 'center';
  range.format.verticalAlignment = 'center';
  range.format.wrapText = true;
  range.format.rowHeight = 35;
  range.format.columnWidth = 13;
}

frame(weekly, 'Shift Sync pay tracker', 'V', 'Enter your rates on the Rates tab before relying on an estimate. All amounts are ' + currency + '.', weekHeaders);
frame(rates, 'Your hourly rates', 'O', 'Enter your full hourly rate for each category. Include any loading that already applies to the rate.', rateHeaders);
weekly.freezePanes.freezeRows(7);
weekly.getRange('V:V').format.columnWidth = 26;
rates.getRange('B:C').format.columnWidth = 16;
rates.getRange('B8').values = [[46020]];
rates.getRange('B8').setNumberFormat(dateFormat);
rates.getRange('C8').values = [['Current rates']];
rates.getRange('E8:O8').setNumberFormat(money);
rates.getRange('E8:O8').format.fill = '#FFF3D9';
rates.getRange('E8:O8').format.font.color = '#1D4ED8';
rates.getRange('B10').values = [['Enter laundry allowance per shift if it applies. Leave unused categories blank.']];

const firstSerial = (Date.UTC(2025, 11, 29) - Date.UTC(1899, 11, 30)) / 86400000;
const weekCount = 262;
const lastRow = 7 + weekCount;
weekly.getRange('B8:D' + lastRow).values = Array.from({length:weekCount}, (_, i) => [
  i + 1, firstSerial + i * 7, firstSerial + i * 7 + 6
]);
weekly.getRange('C8:D' + lastRow).setNumberFormat(dateFormat);
weekly.getRange('E8:N' + lastRow).setNumberFormat(duration);
weekly.getRange('P8:T' + lastRow).setNumberFormat(money);
weekly.getRange('P8:S' + lastRow).format.fill = '#FFF7E6';
weekly.getRange('P8:S' + lastRow).format.font.color = '#1D4ED8';
weekly.getRange('T8:T' + lastRow).format.font.color = '#173B62';

const formulas = Array.from({length:weekCount}, (_, i) => {
  const r = i + 8;
  const needed = rateColumns.map(c => 'AND(' + c + r + '>0,COUNT(Rates!$' + c + '$8)=0)').join(',');
  const sum = rateColumns.map(c => 'ROUND(' + c + r + '*24*Rates!$' + c + '$8,2)').join('+');
  return [
    '=IF(OR(SUM(E' + r + ':O' + r + ')=0,OR(' + needed + ')),"",' + sum + '+ROUND(O' + r + '*Rates!$O$8,2)+R' + r + '-P' + r + '-Q' + r + ')',
    '=IF(ISNUMBER(S' + r + '),"Received",IF(ISNUMBER(T' + r + '),"Estimate",IF(SUM(E' + r + ':O' + r + ')>0,"Enter rates","")))'
  ];
});
weekly.getRange('T8:U' + lastRow).formulas = formulas;
workbook.recalculate();
await (await SpreadsheetFile.exportXlsx(workbook)).save(output);
const opened = await SpreadsheetFile.importXlsx(await FileBlob.load(output));
const reopened = opened.worksheets.getItem('Weekly pay');
if (reopened.getRange('C7').values[0][0] !== 'Week starting' ||
    !reopened.getRange('T8').formulas[0][0] ||
    reopened.getRange('C8').values[0][0] !== firstSerial) {
  throw new Error('Template columns, dates or estimate formulas failed verification.');
}
console.log('Verified opening week and estimate formula in exported template.');
