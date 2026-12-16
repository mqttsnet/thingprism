// Stand-in creator pages. window.MOCK = {platform, name, base, signedIn, mode} comes from server.py.
;(function () {
  const M = window.MOCK
  const app = document.getElementById('app')

  const SITES = {
    douyin: {
      login: '/',
      upload: '/creator-micro/content/upload',
      editor: '/creator-micro/content/post/video',
      manage: '/creator-micro/content/manage',
      nav: ['首页', '内容管理', '数据中心'],
      publishLabel: '发布作品',
    },
    kuaishou: {
      login: '/',
      upload: '/article/publish/video',
      manage: '/article/manage/video',
      nav: ['首页', '内容管理', '数据中心'],
      publishLabel: '发布作品',
    },
    xiaohongshu: {
      login: '/login',
      upload: '/publish/publish',
      success: '/publish/success',
      manage: '/new/note-manager',
      nav: ['首页', '笔记管理'],
      publishLabel: '发布笔记',
    },
    xianyu: {
      login: '/',
      upload: '/publish',
      manage: '/personal',
      nav: ['首页', '我的闲鱼'],
      publishLabel: '发闲置',
    },
  }
  // The post settings each stand-in page offers: [key, group label, choices]; the first is the default.
  const SETTINGS = {
    douyin: [
      ['visibility', '谁可以看', ['公开', '好友可见', '仅自己可见']],
      ['allow_download', '保存权限', ['允许', '不允许']],
      ['declaration', '作品声明', ['不声明', '原创', '内容由AI生成']],
    ],
    kuaishou: [
      ['visibility', '谁可以看', ['公开', '仅自己可见']],
      ['allow_download', '下载权限', ['允许', '不允许']],
    ],
    xiaohongshu: [
      ['visibility', '可见范围', ['公开可见', '仅自己可见']],
      ['declaration', '内容声明', ['不声明', '原创声明', '笔记含AI合成内容']],
    ],
  }
  const site = SITES[M.platform]
  const here = location.pathname.slice(M.base.length) || '/'

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag)
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key.startsWith('on')) node.addEventListener(key.slice(2), value)
      else if (value === true) node.setAttribute(key, '')
      else if (value !== false && value != null) node.setAttribute(key, value)
    }
    for (const child of children.flat()) {
      if (child != null) node.append(child.nodeType ? child : document.createTextNode(String(child)))
    }
    return node
  }

  function go(path) {
    location.href = M.base + path
  }

  function toast(text) {
    app.append(el('div', { class: 'toast', role: 'alert' }, text))
  }

  async function sendPost(post) {
    const response = await fetch(M.base + '/_posts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(post),
    })
    return response.ok
  }

  function render(...nodes) {
    app.replaceChildren(...nodes)
  }

  // ------------------------------------------------------------------ signed out

  function loginView() {
    render(
      el(
        'main',
        { class: 'login' },
        el('h1', {}, M.name),
        el('div', { class: 'tabs' }, el('span', { class: 'on' }, '扫码登录'), el('span', {}, '手机号登录')),
        el('div', { class: 'qr' }, '二维码（测试）'),
        el(
          'button',
          {
            class: 'primary',
            onclick: async () => {
              await fetch(M.base + '/_login', { method: 'POST' })
              go(site.manage)
            },
          },
          '模拟扫码登录',
        ),
      ),
    )
  }

  // ------------------------------------------------------------------ signed in

  function frame(...content) {
    return [
      el(
        'header',
        {},
        el('strong', {}, M.name),
        el(
          'nav',
          {},
          site.nav.map((item) => el('a', { href: M.base + site.manage }, item)),
          el('a', { class: 'cta', href: M.base + site.upload }, site.publishLabel),
        ),
      ),
      el('main', {}, ...content),
    ]
  }

  function challenge() {
    render(
      ...frame(
        el(
          'div',
          { class: 'modal' },
          el('h2', {}, '安全验证'),
          el('p', {}, '请拖动滑块完成验证'),
          el('div', { class: 'slider' }, el('span', {}, '→')),
          el(
            'button',
            {
              onclick: async () => {
                await fetch('/_mock/mode', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ platform: M.platform, mode: 'normal' }),
                })
                location.reload()
              },
            },
            '完成验证',
          ),
        ),
      ),
    )
  }

  function manageView() {
    render(...frame(el('h1', {}, site.nav[1]), el('p', { class: 'muted' }, '这里列出已发布的作品（测试站点不保存）。')))
  }

  /**
   * The upload step: a file input; `then(files)` continues with the chosen files. In the
   * `page-changed` mode the site has "redesigned" it: the input no longer says which files it takes.
   */
  function picker(accept, multiple, label, then) {
    const input = el('input', { type: 'file', accept: M.mode === 'page-changed' ? null : accept, multiple, hidden: true })
    input.addEventListener('change', () => {
      const files = [...input.files].map((f) => f.name)
      if (files.length) then(files)
    })
    return el('label', { class: 'drop' }, label, input)
  }

  /** "上传中" for a moment, then done (or failed); enables `button` when done. */
  function uploading(status, button, onDone) {
    status.textContent = '上传中 30%'
    const cancel = el('button', { class: 'link' }, '取消上传')
    status.after(cancel)
    setTimeout(() => {
      cancel.remove()
      if (M.mode === 'upload-fails') {
        status.textContent = '上传失败，请重试'
        return
      }
      status.textContent = '上传完成'
      button.disabled = false
      if (onDone) onDone()
    }, 1200)
  }

  /** The cover area: an image input; "封面已上传" once the picture is in. */
  function coverArea() {
    const status = el('span', { class: 'status' }, '未设置封面')
    const area = el('section', { 'aria-label': '封面', class: 'cover' }, el('h3', {}, '封面'))
    const input = el('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true })
    input.addEventListener('change', () => {
      const file = input.files[0]
      if (!file) return
      status.textContent = '封面上传中'
      setTimeout(() => {
        if (M.mode === 'upload-fails') {
          status.textContent = '封面上传失败'
          return
        }
        area.dataset.cover = file.name
        status.textContent = `封面已上传：${file.name}`
      }, 300)
    })
    area.append(el('label', { class: 'drop' }, '上传封面', input), status)
    return area
  }

  /** The post settings of this site, as radio groups. */
  function settingsArea() {
    const groups = (SETTINGS[M.platform] || []).map(([key, label, choices]) =>
      el(
        'fieldset',
        { role: 'radiogroup', 'aria-label': label, 'data-key': key },
        el('legend', {}, label),
        choices.map((choice, index) =>
          el('label', {}, el('input', { type: 'radio', name: key, value: choice, checked: index === 0 }), choice),
        ),
      ),
    )
    return el('section', { 'aria-label': '发布设置', class: 'settings' }, el('h3', {}, '发布设置'), groups)
  }

  function chosen(cover, settings) {
    const picked = {}
    for (const group of settings.querySelectorAll('[data-key]')) {
      picked[group.dataset.key] = group.querySelector('input:checked').value
    }
    return { cover: cover.dataset.cover || null, settings: picked }
  }

  function text(field) {
    return field.tagName === 'TEXTAREA' || field.tagName === 'INPUT' ? field.value : field.innerText
  }

  function publishButton(collect, after) {
    const button = el('button', { class: 'primary', disabled: true }, '发布')
    button.addEventListener('click', async () => {
      button.disabled = true
      const ok = await sendPost(collect())
      if (!ok) {
        toast('请先登录')
        return
      }
      if (M.mode === 'no-receipt') return
      if (after) after()
      else toast('发布成功')
    })
    return button
  }

  function videoEditor(files) {
    const status = el('p', { class: 'status' })
    const title =
      M.platform === 'douyin' ? el('input', { placeholder: '填写作品标题，为作品获得更多流量', maxlength: 30 }) : null
    const description =
      M.platform === 'douyin'
        ? el('div', { contenteditable: 'true', class: 'editor', 'data-placeholder': '添加作品简介' })
        : el('textarea', { placeholder: '添加合适的话题和描述，作品能获得更多推荐～' })
    const cover = coverArea()
    const settings = settingsArea()
    const button = publishButton(() => ({
      format: 'video',
      title: title ? title.value : '',
      text: text(description),
      files,
      ...chosen(cover, settings),
    }))
    render(
      ...frame(
        el('h1', {}, '发布视频'),
        el('p', {}, '已选择：', files.join('、')),
        status,
        title && el('label', {}, '作品标题', title),
        el('label', {}, '作品描述', description),
        cover,
        settings,
        el('div', { class: 'actions' }, button, el('button', {}, '暂存离开')),
      ),
    )
    uploading(status, button)
  }

  function videoUpload() {
    render(
      ...frame(
        el('h1', {}, '发布视频'),
        picker('video/mp4,video/quicktime', false, '点击上传视频', (files) => {
          if (site.editor) history.pushState({}, '', M.base + site.editor)
          videoEditor(files)
        }),
      ),
    )
  }

  function noteUpload(kind) {
    const tabs = el(
      'div',
      { class: 'tabs' },
      el('span', { class: kind === 'video' ? 'on' : '', onclick: () => noteUpload('video') }, '上传视频'),
      el('span', { class: kind === 'images' ? 'on' : '', onclick: () => noteUpload('images') }, '上传图文'),
    )
    const accept = kind === 'video' ? 'video/mp4,video/quicktime' : 'image/png,image/jpeg,image/webp'
    render(
      ...frame(
        el('h1', {}, '发布笔记'),
        tabs,
        picker(accept, kind === 'images', kind === 'video' ? '拖拽视频到此或点击上传' : '拖拽图片到此或点击上传', (files) =>
          noteEditor(kind, files),
        ),
      ),
    )
  }

  function noteEditor(kind, files) {
    const status = el('p', { class: 'status' })
    const title = el('input', { placeholder: '填写标题会有更多赞哦～', maxlength: 20 })
    const body = el('div', {
      contenteditable: 'true',
      class: 'editor',
      'data-placeholder': '输入正文描述，真诚有价值的分享予人温暖',
    })
    const cover = coverArea()
    const settings = settingsArea()
    const button = publishButton(
      () => ({ format: kind, title: title.value, text: body.innerText, files, ...chosen(cover, settings) }),
      () => go(site.success),
    )
    render(
      ...frame(
        el('h1', {}, kind === 'video' ? '发布视频笔记' : '发布图文笔记'),
        el('p', {}, '已选择：', files.join('、')),
        status,
        title,
        body,
        cover,
        settings,
        el('div', { class: 'actions' }, button, el('button', {}, '暂存离开')),
      ),
    )
    uploading(status, button)
  }

  function successView() {
    render(...frame(el('h1', { class: 'done' }, '发布成功'), el('a', { href: M.base + site.upload }, '再发一篇')))
  }

  function listingForm() {
    const status = el('p', { class: 'status' })
    const description = el('textarea', { placeholder: '描述一下宝贝的品牌型号、货品来源、新旧程度…' })
    const price = el('input', { placeholder: '¥0.00', inputmode: 'decimal' })
    let files = []
    const button = publishButton(() => ({ format: 'images', text: description.value, price: price.value, files }))
    render(
      ...frame(
        el('h1', {}, '发闲置'),
        picker('image/*', true, '添加图片', (chosen) => {
          files = chosen
          status.textContent = `已添加 ${chosen.length} 张图片`
          button.disabled = false
        }),
        status,
        el('label', {}, '宝贝描述', description),
        el('label', {}, '价格', price),
        el('label', {}, '分类', el('select', {}, el('option', {}, '请选择分类'), el('option', {}, '家居日用'))),
        el('label', {}, '成色', el('select', {}, el('option', {}, '请选择'), el('option', {}, '全新'))),
        el('div', { class: 'actions' }, button),
      ),
    )
  }

  // ------------------------------------------------------------------ routing

  if (!M.signedIn) return loginView()
  if (here.startsWith(site.upload) || (site.editor && here.startsWith(site.editor))) {
    if (M.mode === 'challenge') return challenge()
    if (M.platform === 'xiaohongshu') return noteUpload('video')
    if (M.platform === 'xianyu') return listingForm()
    return videoUpload()
  }
  if (site.success && here.startsWith(site.success)) return successView()
  return manageView()
})()
