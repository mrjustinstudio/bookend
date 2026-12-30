// Bookend: book pages open as blob: documents under Bookend's page rules,
// which allow no inline styles (style-src 'self' blob:). So before a book's
// page is written out, each <style> block becomes a <link> to a blob: style
// sheet in the same place (so the same order in the cascade), and each style
// attribute is kept as data-bookend-style. As the page loads, restoreStyles()
// puts those back through the DOM (el.style.cssText), which the rules allow,
// before the page is laid out.

const ATTR = 'data-bookend-style'
const XHTML = 'http://www.w3.org/1999/xhtml'
const SVG = 'http://www.w3.org/2000/svg'

export const cssURL = css => URL.createObjectURL(new Blob([css], { type: 'text/css' }))

// `toURL(css, n)` gives the blob: URL for a page's nth style block (the
// loader keeps track of it, to free it with the page).
export const moveStyles = async (doc, toURL = cssURL) => {
    let n = 0
    for (const el of Array.from(doc.querySelectorAll('style'))) {
        const css = el.textContent
        if (!css.trim()) {
            el.remove()
            continue
        }
        const href = await toURL(css, n++)
        const head = doc.head ?? doc.querySelector('head')
        if (el.namespaceURI === XHTML || el.namespaceURI === null) {
            const link = doc.createElementNS(el.namespaceURI ?? XHTML, 'link')
            link.setAttribute('rel', 'stylesheet')
            link.setAttribute('href', href)
            for (const name of ['media', 'title'])
                if (el.hasAttribute(name)) link.setAttribute(name, el.getAttribute(name))
            el.replaceWith(link)
        } else if (head) {
            // A style block inside a picture (SVG) applies to the whole page
            // anyway: its sheet joins the page's head.
            const link = doc.createElementNS(head.namespaceURI ?? XHTML, 'link')
            link.setAttribute('rel', 'stylesheet')
            link.setAttribute('href', href)
            head.append(link)
            el.remove()
        } else if (doc.documentElement?.namespaceURI === SVG) {
            // A page that is only a picture: an xml-stylesheet line.
            doc.insertBefore(doc.createProcessingInstruction('xml-stylesheet',
                `href="${href}" type="text/css"`), doc.documentElement)
            el.remove()
        } else el.remove()
    }
    for (const el of doc.querySelectorAll('[style]')) {
        el.setAttribute(ATTR, el.getAttribute('style'))
        el.removeAttribute('style')
    }
    return doc
}

export const restoreStyles = doc => {
    for (const el of doc?.querySelectorAll?.(`[${ATTR}]`) ?? []) {
        if (el.style) el.style.cssText = el.getAttribute(ATTR)
        el.removeAttribute(ATTR)
    }
}
