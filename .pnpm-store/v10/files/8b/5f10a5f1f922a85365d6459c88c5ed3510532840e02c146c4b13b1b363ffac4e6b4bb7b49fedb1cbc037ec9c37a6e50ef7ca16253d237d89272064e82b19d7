const require_index = require("../utils/index.js");
const require_casing = require("../utils/casing.js");
const require_inline_non_void_elements = require("../utils/inline-non-void-elements.json.js");
// lib/rules/singleline-html-element-content-newline.ts
/**
* @author Yosuke Ota
* See LICENSE file in root directory for full license.
*/
function isSinglelineElement(element) {
	return element.loc.start.line === element.endTag.loc.start.line;
}
function parseOptions(options) {
	return Object.assign({
		ignores: [
			"pre",
			"textarea",
			"router-link",
			"nuxt-link",
			...require_inline_non_void_elements
		],
		externalIgnores: [],
		ignoreWhenNoAttributes: true,
		ignoreWhenEmpty: true,
		ignoreComments: false
	}, options);
}
function isHTMLComment(token) {
	return token.type === "HTMLComment";
}
/**
* Check whether the content between the given start and end is empty or not.
* This ignores whitespaces, doesn't ignore comments.
*/
function isEmpty(startTagOrComment, endTagOrComment, sourceCode) {
	const start = startTagOrComment.range[1];
	const end = endTagOrComment.range[0];
	return sourceCode.text.slice(start, end).trim() === "";
}
var singleline_html_element_content_newline_default = {
	meta: {
		type: "layout",
		docs: {
			description: "require a line break before and after the contents of a singleline element",
			categories: ["vue3-strongly-recommended", "vue2-strongly-recommended"],
			url: "https://eslint.vuejs.org/rules/singleline-html-element-content-newline.html"
		},
		fixable: "whitespace",
		schema: [{
			type: "object",
			properties: {
				ignoreWhenNoAttributes: { type: "boolean" },
				ignoreWhenEmpty: { type: "boolean" },
				ignores: {
					type: "array",
					items: { type: "string" },
					uniqueItems: true
				},
				externalIgnores: {
					type: "array",
					items: { type: "string" },
					uniqueItems: true
				},
				ignoreComments: { type: "boolean" }
			},
			additionalProperties: false
		}],
		messages: {
			unexpectedAfterClosingBracket: "Expected 1 line break after opening tag (`<{{name}}>`), but no line breaks found.",
			unexpectedBeforeOpeningBracket: "Expected 1 line break before closing tag (`</{{name}}>`), but no line breaks found."
		}
	},
	create(context) {
		const options = parseOptions(context.options[0]);
		const ignores = /* @__PURE__ */ new Set([...options.ignores, ...options.externalIgnores]);
		const ignoreWhenNoAttributes = options.ignoreWhenNoAttributes;
		const ignoreWhenEmpty = options.ignoreWhenEmpty;
		const ignoreComments = options.ignoreComments;
		const sourceCode = context.sourceCode;
		const template = sourceCode.parserServices.getTemplateBodyTokenStore && sourceCode.parserServices.getTemplateBodyTokenStore();
		let inIgnoreElement = null;
		function isIgnoredElement(node) {
			return ignores.has(node.name) || ignores.has(require_casing.pascalCase(node.rawName)) || ignores.has(require_casing.kebabCase(node.rawName));
		}
		return require_index.default.defineTemplateBodyVisitor(context, {
			VElement(node) {
				if (inIgnoreElement) return;
				if (isIgnoredElement(node)) {
					inIgnoreElement = node;
					return;
				}
				if (node.startTag.selfClosing || !node.endTag) return;
				const elem = node;
				if (!isSinglelineElement(elem) || ignoreWhenNoAttributes && elem.startTag.attributes.length === 0) return;
				const getTokenOption = {
					includeComments: true,
					filter: (token) => token.type !== "HTMLWhitespace"
				};
				let startTagOrComment = elem.startTag;
				let endTagOrComment = elem.endTag;
				let contentFirst = template.getTokenAfter(startTagOrComment, getTokenOption);
				let contentLast = template.getTokenBefore(endTagOrComment, getTokenOption);
				if (ignoreComments) {
					while (isHTMLComment(contentFirst)) {
						startTagOrComment = contentFirst;
						contentFirst = template.getTokenAfter(contentFirst, getTokenOption);
					}
					while (isHTMLComment(contentLast)) {
						endTagOrComment = contentLast;
						contentLast = template.getTokenBefore(contentLast, getTokenOption);
					}
				}
				if (ignoreWhenEmpty && elem.children.length === 0 && template.getFirstTokensBetween(startTagOrComment, endTagOrComment, getTokenOption).length === 0) return;
				context.report({
					node: template.getLastToken(elem.startTag),
					loc: {
						start: startTagOrComment.loc.end,
						end: contentFirst.loc.start
					},
					messageId: "unexpectedAfterClosingBracket",
					data: { name: elem.rawName },
					fix(fixer) {
						const range = [startTagOrComment.range[1], contentFirst.range[0]];
						return fixer.replaceTextRange(range, "\n");
					}
				});
				if (isEmpty(startTagOrComment, endTagOrComment, sourceCode)) return;
				context.report({
					node: template.getFirstToken(elem.endTag),
					loc: {
						start: contentLast.loc.end,
						end: endTagOrComment.loc.start
					},
					messageId: "unexpectedBeforeOpeningBracket",
					data: { name: elem.rawName },
					fix(fixer) {
						const range = [contentLast.range[1], endTagOrComment.range[0]];
						return fixer.replaceTextRange(range, "\n");
					}
				});
			},
			"VElement:exit"(node) {
				if (inIgnoreElement === node) inIgnoreElement = null;
			}
		});
	}
};
module.exports = singleline_html_element_content_newline_default;
