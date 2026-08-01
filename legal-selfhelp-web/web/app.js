(() => {
  'use strict';

  // ---------- 全局错误可见化(便于排查) ----------
  function showScriptError(msg) {
    const banner = document.getElementById('js-error-banner');
    if (banner) {
      banner.hidden = false;
      banner.textContent = '页面脚本出错：' + msg;
    }
  }
  window.addEventListener('error', (e) => {
    const line = e.error && e.error.stack ? ' ' + e.error.stack.split('\n')[1] : '';
    showScriptError((e.message || '未知错误') + line);
  });
  window.addEventListener('unhandledrejection', (e) => {
    const msg = (e.reason && e.reason.message) || '未知错误';
    showScriptError(msg);
  });

  const $ = (id) => document.getElementById(id);
  const chat = $('chat');
  const messagesEl = $('messages');
  const input = $('input');
  const btnSend = $('btn-send');
  const typing = $('typing');
  const emptyState = $('empty-state');
  const btnClear = $('btn-clear');
  const btnFeatures = $('btn-features');
  const featureModal = $('feature-modal');
  const featureClose = $('feature-close');
  const detailModal = $('detail-modal');
  const detailClose = $('detail-close');
  const detailCancel = $('detail-cancel');
  const detailStart = $('detail-start');
  const detailTitle = $('detail-title');
  const detailDesc = $('detail-desc');
  const detailHint = $('detail-hint');
  const detailPrompt = $('detail-prompt');
  const disclaimerToggle = $('disclaimer-toggle');
  const disclaimerBody = $('disclaimer-body');
  const toast = $('toast');

  let history = [];
  let sending = false;
  let controller = null;
  let toastTimer = null;

  // ============ 功能面板数据 ============
  const FEATURES = [
  {
    group: '常见纠纷剧本',
    items: [
      { icon: '💵', title: '借钱不还', desc: '从今天到拿到钱', hint: '我会按流程帮你走：定性、证据、时效、文书、执行。最好先告诉我：借了多少、什么时候借的、有没有欠条、对方还过钱吗。', prompt: '2023年朋友借了我5万，说好一年还，到现在一分没还。我只有微信转账记录和聊天记录，没有欠条，他在杭州。' },
      { icon: '🏢', title: '被辞退欠薪', desc: '劳动仲裁全流程', hint: '我会带你走劳动仲裁：确认违法辞退、算补偿、写申请书。最好先告诉我：工作几年、月薪多少、辞退理由、欠几个月工资。', prompt: '公司没跟我商量就把我辞了，说我能力不行，没给任何补偿，还欠我2个月工资没发。我在这干了3年，月薪8000。' },
      { icon: '🏠', title: '押金不退', desc: '租房纠纷怎么处理', hint: '我会按租赁纠纷给你步骤：催告、投诉、起诉/仲裁。最好先告诉我：押金多少、有没有合同、房东为什么不退。', prompt: '我租房到期退租，房东说我弄坏了东西，押金5000不退，还多扣了一个月房租。合同里没写这种情况。' },
      { icon: '🛒', title: '买到假货', desc: '退一赔三怎么告', hint: '我会帮你判断是否构成欺诈、怎么固定证据、向谁投诉或起诉。最好先告诉我：买的是什么、多少钱、在哪个平台、商家怎么说的。', prompt: '我在商场花3000买了块表，回去发现是高仿，商家不承认也不退，只同意换货。' },
      { icon: '🚗', title: '交通事故', desc: '被撞了对方不赔', hint: '我会帮你理清责任认定、赔偿项目、保险流程。最好先告诉我：事故经过、有没有报警/责任认定书、伤情。', prompt: '我开车被追尾，交警判对方全责。他只买了交强险，不赔我修车钱和误工费，医药费也是我垫的。' },
      { icon: '💔', title: '离婚', desc: '感情破裂怎么离', hint: '我会帮你判断协议离婚还是诉讼离婚，以及孩子抚养、财产分割的要点。', prompt: '我老公出轨了，我想离婚。孩子8岁一直跟着我，房子是婚后一起买的但写他名字，他不同意协议离婚。' },
      { icon: '🏥', title: '工伤', desc: '上班受伤公司不认', hint: '我会带你走工伤认定和赔偿流程。最好先告诉我：受伤经过、有没有合同、公司态度。', prompt: '我在工厂上班时手被机器压伤，公司说不是工伤不管我，医药费也不报，公司还没给我买社保。' },
      { icon: '📦', title: '网购纠纷', desc: '质量问题商家不退', hint: '我会帮你判断退货退款权利、平台投诉渠道、必要时起诉。', prompt: '我在网上买了个手机，用了三天就黑屏了，商家只修不退，平台也不管。订单和聊天记录我都留着。' },
      { icon: '🏢', title: '物业纠纷', desc: '物业不作为乱收费', hint: '我会帮你理清物业的责任边界、投诉渠道和拒交物业费的风险。', prompt: '我们小区物业收了物业费，楼道脏乱、电梯经常坏，还强制收停车费，很多业主不满意。' },
      { icon: '⚰️', title: '遗产继承', desc: '家人去世争遗产', hint: '我会帮你理清继承顺序、遗嘱效力、房产过户流程。', prompt: '我父亲去世了，留下一套房子和20万存款。后妈带了个继弟，现在要分房子，父亲生前没立遗嘱。' },
      { icon: '🔨', title: '装修纠纷', desc: '装修公司偷工减料跑路', hint: '我会帮你理清合同责任、验收要点、怎么索赔。最好先告诉我：有没有合同、付了多少钱、现在什么状态。', prompt: '装修公司收了我8万，干到一半就停工了，现在电话不接。合同写3个月完工，已经5个月了。' },
      { icon: '🎓', title: '培训班跑路', desc: '预付学费退不回', hint: '我会帮你判断预付费退款权利、找谁投诉、怎么起诉。最好先告诉我：交了多少钱、还剩多少课时、机构什么状态。', prompt: '我在培训班交了2万学费，上了5节课机构就关门了，老板联系不上。合同和转账记录都有。' },
      { icon: '💧', title: '楼上漏水', desc: '邻里纠纷怎么处理', hint: '我会帮你按侵权责任走：固定证据、协商、物业调解、起诉。', prompt: '楼上漏水把我家天花板和衣柜泡坏了，楼上邻居不承认是他们的责任，物业调解了两次没结果。' },
      { icon: '🤝', title: '被中介骗', desc: '租房/劳务中介骗钱', hint: '我会帮你判断是民事欺诈还是刑事诈骗、怎么固定证据、去哪告。', prompt: '我通过中介租房，交了押金和一个月中介费，结果房子是假的，中介也失联了，我有转账记录。' },
    ],
  },
  {
    group: '帮你写材料',
    items: [
      { icon: '📄', title: '写告状文书', desc: '去法院告对方用的（起诉状）', hint: '我会帮你起草“去法院告对方”的状子。你最好先准备：你和对方的姓名、住址、手机号，欠了多少钱、什么时候的事、有什么证据。写完后务必找执业律师核对再提交。', prompt: '朋友2023年借了我5万，说好一年还，到现在一分没还。我有微信转账记录和聊天记录，没有欠条。他在杭州，我在上海。想请你帮我写一份起诉状。' },
      { icon: '🛡️', title: '被告了怎么回', desc: '别人告你，写回应材料（答辩状）', hint: '对方去法院告你了，我会帮你写回应材料。先告诉我：对方告你什么、金额多少、你认可哪些、不认可哪些、有什么证据。', prompt: '朋友起诉了我，说我欠他5万没还。我确实借了5万，但已经还了3万，还剩2万，转账记录都在。想请你帮我写答辩状。' },
      { icon: '⚖️', title: '讨工资的申请', desc: '公司欠薪，申请劳动仲裁', hint: '我会帮你起草向劳动仲裁委申请的材料。最好先告诉我：公司名称、你入职多久、月薪多少、欠几个月。', prompt: '公司拖欠我3个月工资，总共2万4，每次问都说下个月发。我在职2年，月薪8000。想请你帮我写劳动仲裁申请书。' },
      { icon: '🔒', title: '先冻住他的钱', desc: '怕对方转走财产（财产保全）', hint: '我会帮你起草冻结对方财产的申请，并说明要交多少担保。最好先告诉我：对方有什么财产线索（银行账户/房子/车）。', prompt: '他欠我5万不还，听说最近在卖房子，我怕他把钱转走，正准备起诉。想请你帮我写财产保全申请。' },
      { icon: '💳', title: '让法院直接催款', desc: '欠条清楚、没争议（支付令）', hint: '如果你的欠条很清楚、对方没法抵赖，可以不用开庭就让法院直接催款。我会帮你判断适不适合、怎么申请。', prompt: '朋友欠我5万，欠条写得清清楚楚，他也承认，就是不还，没有任何争议。想请你帮我看看能不能申请支付令。' },
      { icon: '📋', title: '证据清单', desc: '手头有什么证据，列出来', hint: '我会帮你把现有证据整理成清单，并告诉你还缺什么。最好把手头有的证据都说一遍。', prompt: '我手头有微信转账记录、聊天记录和一张欠条，想起诉要回5万。想请你帮我列一份证据清单，看看还缺什么。' },
      { icon: '✉️', title: '催他还钱的信', desc: '起诉前先正式催一次（催告函）', hint: '我会帮你写一封正式的催款信，并告诉你怎么发、怎么留证据。有时候一封正式的信就能让对方还钱。', prompt: '朋友欠我5万，2023年借的，已经逾期一年了，催过几次都没用。想请你帮我写一封正式的催款信。' },
    ],
  },
  {
    group: '流程怎么办',
    items: [
      { icon: '🏛️', title: '怎么去法院告', desc: '带什么材料、花多少钱（立案）', hint: '我会给你完整的流程：去哪个法院、带什么材料、交多少钱、常见坑。', prompt: '我想起诉朋友要回5万借款，他在杭州，我在上海，欠条和转账记录都有。想请你告诉我立案要准备什么、去哪个法院、花多少钱。' },
      { icon: '🎤', title: '上法庭那天', desc: '第一次开庭别慌（开庭）', hint: '开庭就是“上法庭打官司”的那一天。我会告诉你当天带什么、法官问话怎么答、怎么说话。', prompt: '我下周第一次开庭，是民间借贷的原告。欠条和转账记录都有，对方说钱已经还了。想请你告诉我开庭当天带什么、法官问话怎么答。' },
      { icon: '🔁', title: '输了想翻盘', desc: '一审输了，怎么办（上诉）', hint: '我会告诉你上诉的期限（通常15天）、上诉状怎么写、二审流程。', prompt: '我一审输了，判我还钱。我觉得判决不对，想上诉。想请你告诉我上诉期多久、上诉状怎么写。' },
      { icon: '💰', title: '赢了拿不到钱', desc: '去法院申请强制执行', hint: '我会告诉你申请强制执行的流程、期限、材料，以及对方真没钱怎么办。', prompt: '我赢了官司，判决对方还我5万，但他一直不履行。想请你告诉我怎么申请强制执行。' },
      { icon: '🤝', title: '对方想私了', desc: '调解谈判怎么谈', hint: '我会教你调解谈判的策略和底线怎么设，别被糊弄。', prompt: '对方欠我5万，现在想调解，只愿意还一半。想请你教我怎么谈、底线怎么设。' },
    ],
  },
  {
    group: '先评估一下',
    items: [
      { icon: '🎯', title: '我这官司能赢吗', desc: '先别急，评估一下', hint: '我会按 5 个维度给你参考性评估（不是保证）。信息越全评估越准。', prompt: '朋友2023年借我5万，有转账记录和聊天记录，他承认借钱，但说没钱还。想请你评估一下我这官司胜算多大。' },
      { icon: '🗺️', title: '该去哪个法院告', desc: '管这事的是哪个法院', hint: '我会帮你判断该去哪个法院、案由是什么。', prompt: '朋友在外地欠我5万，有借条。我不清楚该去哪个法院告，也不知道有没有过诉讼时效。' },
      { icon: '⏰', title: '这事还能告吗', desc: '是不是过期了（诉讼时效）', hint: '我会帮你算还有没有效，以及怎么“续命”——法律上叫中断诉讼时效。', prompt: '我的欠条是2019年的，这几年一直在催他还，但他总是拖。想请你帮我看看是不是过了诉讼时效，还能不能告。' },
    ],
  },
  {
    group: '证据怎么弄',
    items: [
      { icon: '📱', title: '微信记录怎么留证', desc: '转账记录怎么变有效证据', hint: '我会教你微信记录的取证方法：怎么固定、要不要公证、开庭怎么出示。', prompt: '我只有微信转账记录和聊天记录，想起诉要回5万。想请你教我怎么把微信记录变成有效证据，要不要公证。' },
      { icon: '🎙️', title: '偷录的录音能用吗', desc: '偷偷录音算不算数', hint: '我会告诉你录音证据什么时候合法、怎么录才有效。', prompt: '我和对方谈话时偷偷录了音，他在录音里承认借钱了。想请你帮我看看这段录音法庭上能不能用。' },
      { icon: '📜', title: '要不要去公证', desc: '哪些证据值得公证', hint: '我会帮你判断哪些证据值得公证、公证怎么收费、怎么办。', prompt: '我手头有欠条、微信记录和录音，想请你帮我看看哪些值得办公证、怎么收费。' },
    ],
  },
  {
    group: '提前练一练',
    items: [
      { icon: '🎭', title: '模拟上法庭', desc: '你演法官和对方，挑我毛病', hint: '我会扮演法官和对方，针对你的案子提问、挑毛病，帮你提前演练。记得先把你的情况说清楚。', prompt: '朋友2023年借我5万，只有微信转账记录，他现在说钱已经还了。我下周开庭，想请你扮演法官和对方，针对我的案子提问、挑毛病，帮我练一遍。' },
      { icon: '🗣️', title: '演练怎么谈', desc: '先练调解谈判', hint: '我会扮演对方陪你练谈判，练完你更有底气。', prompt: '对方欠我5万，想调解，只愿意还一半，我想争取全款。想请你扮演对方，陪我演练一下怎么谈。' },
    ],
  },
  {
    group: '📎 证据整理',
    items: [
      { icon: '🗂️', title: '整理证据', desc: '上传证据，律师帮你分类编号、查缺漏、打包下载', hint: '', prompt: '', evidence: true },
    ],
  },
];
  // ---------- 交互式选项块(解析【选项】为可点击按钮) ----------
  function parseOptions(text) {
    const marker = text.indexOf('【选项】');
    if (marker === -1) return { body: text, options: [] };
    const rest = text.slice(marker + '【选项】'.length);
    const options = [];
    for (const line of rest.split('\n')) {
      const m = line.trim().match(/^[-*•]\s+(.+)$/);
      if (m) options.push(m[1].replace(/\*\*/g, '').trim());
      else if (options.length) break;
    }
    let body = text.slice(0, marker).replace(/\s+$/, '');
    if (!body.trim()) body = text;
    return { body, options };
  }

  function attachOptions(bubble, raw) {
    const parsed = parseOptions(raw);
    if (!parsed.options.length || bubble.querySelector('.option-chips')) return;
    const chips = document.createElement('div');
    chips.className = 'option-chips';
    parsed.options.forEach((opt) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'option-chip';
      btn.textContent = opt;
      btn.addEventListener('click', () => {
        if (sending) { showToast('正在回复中，请稍等'); return; }
        chips.querySelectorAll('button').forEach((b) => { b.disabled = true; });
        btn.classList.add('selected');
        send(opt);
      });
      chips.appendChild(btn);
    });
    bubble.appendChild(chips);
  }

  function finalizeAssistant(bubble, full) {
    bubble.innerHTML = mdLite(parseOptions(full).body);
    addCopyButton(bubble, full);
    attachOptions(bubble, full);
  }

  // ============ 渲染 ============
  function esc(s) {
    return String(s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function buildHubHTML() {
    let html = '';
    html += '<button class="feature-card feature-card-any" type="button" data-any="1">'
      + '<span class="fc-icon">💬</span>'
      + '<span class="fc-title">我的情况不在这上面</span>'
      + '<span class="fc-desc">没关系——直接在下面用大白话描述，任何情况都能问</span>'
      + '</button>';
    for (const group of FEATURES) {
      html += '<section class="hub-group"><h3 class="hub-group-title">' + esc(group.group) + '</h3><div class="hub-grid">';
      for (const item of group.items) {
        html += '<button class="feature-card" type="button" data-idx="' + FEATURES.indexOf(group) + '-' + group.items.indexOf(item) + '">'
          + '<span class="fc-icon">' + item.icon + '</span>'
          + '<span class="fc-title">' + esc(item.title) + '</span>'
          + '<span class="fc-desc">' + esc(item.desc) + '</span>'
          + '</button>';
      }
      html += '</div></section>';
    }
    return html;
  }

  function findItem(idxStr) {
    const [g, i] = idxStr.split('-').map(Number);
    const group = FEATURES[g];
    return group ? group.items[i] : null;
  }

  function bindHub(container) {
    container.querySelectorAll('.feature-card[data-any]').forEach((card) => {
      card.addEventListener('click', onAnyCard);
    });
    container.querySelectorAll('.feature-card:not([data-any])').forEach((card) => {
      card.addEventListener('click', () => {
        const item = findItem(card.dataset.idx);
        if (!item) return;
        if (item.evidence) { if (typeof openEvidence === 'function') openEvidence(); return; }
        openDetail(item);
      });
    });
  }

  // ---------- 全局提示条 ----------
  function showToast(msg) {
    if (!toast) return;
    toast.textContent = msg;
    toast.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, 3200);
  }

  // ---------- "不在这上面" ----------
  function onAnyCard() {
    featureModal.hidden = true;
    detailModal.hidden = true;
    input.placeholder = '任何情况都可以，例如：我被中介骗了押金…';
    input.focus();
    scrollToBottom();
    showToast('直接在输入框用大白话描述你的情况就行，想怎么问都行');
  }

  // ---------- 功能详情弹层 ----------
  function openDetail(item) {
    detailTitle.textContent = item.icon + ' ' + item.title;
    detailDesc.textContent = item.desc;
    detailHint.textContent = '怎么帮你：' + item.hint;
    detailPrompt.value = item.prompt;
    detailModal.hidden = false;
    featureModal.hidden = true;
  }

  function closeDetail() {
    detailModal.hidden = true;
  }

  detailClose.addEventListener('click', closeDetail);
  detailCancel.addEventListener('click', closeDetail);
  detailModal.addEventListener('click', (e) => { if (e.target === detailModal) closeDetail(); });
  detailStart.addEventListener('click', () => {
    const text = detailPrompt.value.trim();
    closeDetail();
    if (text) send(text);
  });

  const hubEl = $('hub');
  if (hubEl) {
    hubEl.innerHTML = buildHubHTML();
    bindHub(hubEl);
  }
  const modalBody = $('feature-modal-body');
  if (modalBody) {
    modalBody.innerHTML = buildHubHTML();
    bindHub(modalBody);
  }

  btnFeatures.addEventListener('click', () => { featureModal.hidden = false; });
  featureClose.addEventListener('click', () => { featureModal.hidden = true; });
  featureModal.addEventListener('click', (e) => { if (e.target === featureModal) featureModal.hidden = true; });

  // ---------- 免责声明 ----------
  if (disclaimerToggle) {
    disclaimerToggle.addEventListener('click', () => {
      const open = disclaimerBody.hidden;
      disclaimerBody.hidden = !open;
      disclaimerToggle.setAttribute('aria-expanded', String(open));
      disclaimerToggle.textContent = open ? '重要提示（点击收起）' : '⚠ 重要提示（必读）';
    });
  }

  // ---------- 渲染工具 ----------
  function inlineFormat(s) {
    return s
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>');
  }

  function renderTables(html) {
    const tables = [];
    html = html.replace(/((?:^\|[^\n]*\|[ \t]*\r?\n)+)/gm, (block) => {
      const rows = block.trim().split('\n')
        .map((r) => r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim()));
      const isSep = (r) => r.length > 0 && r.every((c) => /^:?-{2,}:?$/.test(c));
      const sepIdx = rows.findIndex(isSep);
      let head = null;
      let body = rows;
      if (sepIdx > 0) { head = rows[0]; body = rows.slice(sepIdx + 1); }
      let t = '<table>';
      if (head) t += '<thead><tr>' + head.map((c) => '<th>' + inlineFormat(c) + '</th>').join('') + '</tr></thead>';
      t += '<tbody>';
      for (const r of body) t += '<tr>' + r.map((c) => '<td>' + inlineFormat(c) + '</td>').join('') + '</tr>';
      t += '</tbody></table>';
      tables.push(t);
      return '\u0000T' + (tables.length - 1) + '\u0000';
    });
    return { html, tables };
  }

  function mdLite(src) {
    let html = esc(src);
    html = html.replace(/```([\s\S]*?)```/g, (_, code) => '<pre><code>' + code + '</code></pre>');
    const { html: html2, tables } = renderTables(html);
    const lines = html2.split('\n');
    const out = [];
    let inList = false;
    let listType = '';
    const closeList = () => { if (inList) { out.push(listType === 'ol' ? '</ol>' : '</ul>'); inList = false; } };
    for (const line of lines) {
      const t = line.trim();
      const h = t.match(/^(#{1,4})\s+(.*)$/);
      const ul = t.match(/^[-*•]\s+(.*)$/);
      const ol = t.match(/^\d+[.、]\s+(.*)$/);
      const qt = t.match(/^&gt;\s?(.*)$/);
      const hr = /^[-*_]{3,}$/.test(t);
      if (h) {
        closeList();
        out.push('<h' + h[1].length + '>' + inlineFormat(h[2]) + '</h' + h[1].length + '>');
      } else if (ul || ol) {
        const type = ol ? 'ol' : 'ul';
        if (!inList || listType !== type) {
          closeList();
          out.push(type === 'ol' ? '<ol>' : '<ul>');
          inList = true;
          listType = type;
        }
        out.push('<li>' + inlineFormat((ol ? ol[1] : ul[1])) + '</li>');
      } else if (qt) {
        closeList();
        out.push('<blockquote><p>' + inlineFormat(qt[1]) + '</p></blockquote>');
      } else if (hr) {
        closeList();
        out.push('<hr>');
      } else if (!t) {
        closeList();
      } else {
        closeList();
        out.push('<p>' + inlineFormat(line) + '</p>');
      }
    }
    closeList();
    let result = out.join('\n');
    tables.forEach((tbl, i) => { result = result.replace('\u0000T' + i + '\u0000', tbl); });
    return result;
  }

  function scrollToBottom() {
    if (!chat) return;
    chat.scrollTop = chat.scrollHeight;
  }

  function appendBubble(role, html) {
    const div = document.createElement('div');
    div.className = 'msg ' + role;
    div.innerHTML = html;
    messagesEl.appendChild(div);
    scrollToBottom();
    return div;
  }

  function addCopyButton(bubble, text) {
    const btn = document.createElement('button');
    btn.className = 'copy-btn';
    btn.type = 'button';
    btn.textContent = '复制';
    btn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = '已复制';
        setTimeout(() => { btn.textContent = '复制'; }, 1500);
      } catch (e) {
        btn.textContent = '复制失败';
        setTimeout(() => { btn.textContent = '复制'; }, 1500);
      }
    });
    bubble.appendChild(btn);
  }

  function setSending(on) {
    sending = on;
    btnSend.disabled = on;
    btnSend.textContent = on ? '停止' : '发送';
  }

  // ---------- 发送 ----------
  async function send(text) {
    const content = (text || input.value).trim();
    if (!content || sending) return;

    input.value = '';
    autoResize();
    emptyState.hidden = true;
    history.push({ role: 'user', content });
    appendBubble('user', mdLite(content));
    setSending(true);
    typing.hidden = false;
    scrollToBottom();

    let statutePanel = null;
    controller = new AbortController();
    const assistantBubble = document.createElement('div');
    assistantBubble.className = 'msg assistant';
    messagesEl.appendChild(assistantBubble);

    let full = '';
    let aborted = false;
    try {
      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: history }),
        signal: controller.signal,
      });
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      if (!resp.body) throw new Error('浏览器不支持流式响应');

      const reader = resp.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buf = '';
      let done = false;

      while (!done) {
        const { value, done: streamDone } = await reader.read();
        if (streamDone) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\n\n')) !== -1) {
          const chunk = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          const dataLine = chunk.split('\n').find((l) => l.startsWith('data:'));
          if (!dataLine) continue;
          let payload;
          try { payload = JSON.parse(dataLine.slice(5).trim()); } catch (e) { continue; }
          if (payload.statute_block && payload.statute_block.trim()) {
            const count = (payload.statute_block.match(/- 《/g) || []).length;
            statutePanel = document.createElement('div');
            statutePanel.className = 'statute-panel';
            const head = document.createElement('button');
            head.className = 'statute-toggle';
            head.type = 'button';
            const body = document.createElement('div');
            body.className = 'statute-body';
            body.hidden = true;
            body.textContent = payload.statute_block;
            head.addEventListener('click', () => {
              body.hidden = !body.hidden;
              head.textContent = body.hidden
                ? '📚 依据离线法条（' + count + ' 条，点击展开）'
                : '📚 收起法条';
            });
            head.textContent = '📚 依据离线法条（' + count + ' 条，点击展开）';
            statutePanel.appendChild(head);
            statutePanel.appendChild(body);
            messagesEl.insertBefore(statutePanel, assistantBubble);
          }
          if (payload.error) {
            if (statutePanel) statutePanel.remove();
            assistantBubble.remove();
            appendBubble('error', esc(payload.error));
            done = true;
            break;
          }
          if (payload.delta) {
            full += payload.delta;
            if (messagesEl.contains(assistantBubble)) {
              assistantBubble.innerHTML = mdLite(parseOptions(full).body);
              scrollToBottom();
            }
          }
          if (payload.done) done = true;
        }
      }
      const alive = messagesEl.contains(assistantBubble);
      if (full && alive) {
        finalizeAssistant(assistantBubble, full);
        history.push({ role: 'assistant', content: full });
      } else if (!full && alive && !aborted) {
        if (statutePanel) statutePanel.remove();
        assistantBubble.remove();
      }
    } catch (err) {
      aborted = err.name === 'AbortError';
      const alive = messagesEl.contains(assistantBubble);
      if (aborted) {
        if (full && alive) {
          finalizeAssistant(assistantBubble, full);
          history.push({ role: 'assistant', content: full });
        } else if (alive) {
          if (statutePanel) statutePanel.remove();
          assistantBubble.remove();
        }
      } else {
        if (statutePanel) statutePanel.remove();
        assistantBubble.remove();
        appendBubble('error', esc('请求失败：' + err.message + '。请按 Ctrl+F5 刷新后重试。'));
      }
    } finally {
      controller = null;
      typing.hidden = true;
      setSending(false);
      if (messagesEl.contains(assistantBubble)) scrollToBottom();
    }
  }

  // 发送 / 停止
  btnSend.addEventListener('click', () => {
    if (sending && controller) {
      controller.abort();
    } else {
      send();
    }
  });

  // ---------- 输入框 ----------
  function autoResize() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 120) + 'px';
  }
  input.addEventListener('input', autoResize);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  });

  // 重新开始
  btnClear.addEventListener('click', () => {
    if (controller) controller.abort();
    history = [];
    messagesEl.innerHTML = '';
    emptyState.hidden = false;
    input.value = '';
    autoResize();
  });
  // ============ 证据整理 ============
  let openEvidence = null;
  const evModal = $('evidence-modal');
  if (evModal) {
    const evClose = $('evidence-close');
    const evContext = $('evidence-context');
    const evPick = $('evidence-pick');
    const evFile = $('evidence-file');
    const evList = $('evidence-list');
    const evOrganize = $('evidence-organize');
    const evDownload = $('evidence-download');
    const evStatus = $('evidence-status');
    const evResult = $('evidence-result');

    let evSession = localStorage.getItem('ev_session');
    if (!evSession) {
      evSession = (crypto.randomUUID ? crypto.randomUUID() : 's' + Date.now().toString(36) + Math.random().toString(36).slice(2));
      localStorage.setItem('ev_session', evSession);
    }

    function evApi(path, opts) {
      return fetch(path, opts).then(async (r) => {
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.detail || ('HTTP ' + r.status));
        return data;
      });
    }
    function fmtSize(n) {
      if (n < 1024) return n + 'B';
      if (n < 1024 * 1024) return (n / 1024).toFixed(1) + 'KB';
      return (n / 1024 / 1024).toFixed(1) + 'MB';
    }
    function latestUserText() {
      for (let i = history.length - 1; i >= 0; i--) {
        if (history[i].role === 'user') return history[i].content;
      }
      return '';
    }
    function renderEvList(files) {
      evList.innerHTML = '';
      if (!files.length) {
        const li = document.createElement('li');
        li.className = 'evidence-empty';
        li.textContent = '还没上传证据，点“＋ 添加证据文件”上传';
        evList.appendChild(li);
        return;
      }
      files.forEach((f) => {
        const li = document.createElement('li');
        li.className = 'evidence-item';
        const info = document.createElement('span');
        info.className = 'evidence-item-info';
        info.innerHTML = '<b>' + esc(f.name) + '</b><em>' + esc(f.kind || '') + ' · ' + fmtSize(f.size) + '</em>';
        const del = document.createElement('button');
        del.type = 'button';
        del.className = 'evidence-del';
        del.textContent = '删除';
        del.addEventListener('click', async () => {
          try {
            const d = await evApi('/api/evidence/delete', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ session_id: evSession, filename: f.name }),
            });
            renderEvList(d.files);
          } catch (e) { showToast(e.message); }
        });
        li.appendChild(info);
        li.appendChild(del);
        evList.appendChild(li);
      });
    }
    function refreshEvList() {
      evApi('/api/evidence/list?session_id=' + encodeURIComponent(evSession))
        .then((d) => renderEvList(d.files))
        .catch((e) => showToast(e.message));
    }
    openEvidence = function () {
      featureModal.hidden = true;
      detailModal.hidden = true;
      if (!evContext.value.trim()) evContext.value = latestUserText();
      refreshEvList();
      evResult.hidden = true;
      evStatus.hidden = true;
      evDownload.disabled = true;
      evModal.hidden = false;
    };
    function closeEvidence() { evModal.hidden = true; }
    evClose.addEventListener('click', closeEvidence);
    evModal.addEventListener('click', (e) => { if (e.target === evModal) closeEvidence(); });
    evPick.addEventListener('click', () => evFile.click());
    evFile.addEventListener('change', async () => {
      const files = Array.from(evFile.files || []);
      if (!files.length) return;
      evStatus.hidden = false;
      evStatus.textContent = '正在上传…';
      for (const f of files) {
        const fd = new FormData();
        fd.append('session_id', evSession);
        fd.append('file', f);
        try {
          const d = await evApi('/api/evidence/upload', { method: 'POST', body: fd });
          renderEvList(d.files);
        } catch (e) {
          showToast('上传失败：' + e.message);
        }
      }
      evFile.value = '';
      evStatus.hidden = true;
      evDownload.disabled = true;
    });
    evOrganize.addEventListener('click', async () => {
      evResult.hidden = true;
      evStatus.hidden = false;
      evStatus.textContent = '正在像律师一样整理证据（约 15~30 秒），请稍候…';
      evOrganize.disabled = true;
      try {
        const d = await evApi('/api/evidence/organize', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: evSession, case_context: evContext.value.trim() }),
        });
        renderEvResult(d);
        evDownload.disabled = false;
        evStatus.textContent = '✅ 整理完成，可点击“打包下载”';
      } catch (e) {
        evStatus.textContent = '';
        showToast('整理失败：' + e.message);
      } finally {
        evOrganize.disabled = false;
      }
    });
    evDownload.addEventListener('click', () => {
      window.location.href = '/api/evidence/download?session_id=' + encodeURIComponent(evSession);
    });
    function renderEvResult(d) {
      evResult.hidden = false;
      let html = '<div class="ev-card"><h4>案由判断</h4><p>' + esc(d.case_type || '（未识别）') + '</p></div>';
      html += '<div class="ev-card"><h4>总体评价</h4><p>' + esc(d.summary || '') + '</p></div>';
      if (d.entries && d.entries.length) {
        html += '<div class="ev-card"><h4>证据目录（' + d.entries.length + ' 项）</h4><table class="ev-table"><thead><tr><th>#</th><th>证据名称</th><th>种类</th><th>证明目的</th><th>状态</th></tr></thead><tbody>';
        d.entries.forEach((e) => {
          html += '<tr><td>' + (e.no || '') + '</td><td>' + esc(e.name) + '</td><td>' + esc(e.category || '') + '</td><td>' + esc(e.purpose || '') + '</td><td>' + esc(e.status || '') + '</td></tr>';
        });
        html += '</tbody></table></div>';
      }
      if (d.missing && d.missing.length) {
        html += '<div class="ev-card"><h4>还缺什么</h4><ul class="ev-ul">';
        d.missing.forEach((m) => { html += '<li><b>' + esc(m.item || '') + '</b>：' + esc(m.why || '') + '（' + esc(m.how || '') + '）</li>'; });
        html += '</ul></div>';
      }
      if (d.issues && d.issues.length) {
        html += '<div class="ev-card"><h4>证据瑕疵与补救</h4><ul class="ev-ul">';
        d.issues.forEach((m) => { html += '<li><b>' + esc(m.file || '') + '</b>：' + esc(m.problem || '') + ' → ' + esc(m.fix || '') + '</li>'; });
        html += '</ul></div>';
      }
      evResult.innerHTML = html;
      scrollToBottom();
    }
  }

})();
