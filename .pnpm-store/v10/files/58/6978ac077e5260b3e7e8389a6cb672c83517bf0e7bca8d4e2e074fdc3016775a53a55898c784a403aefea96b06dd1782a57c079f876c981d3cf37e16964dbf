const require_index = require("../utils/index.js");
const require_regexp = require("../utils/regexp.js");
const require_deprecated_html_elements = require("../utils/deprecated-html-elements.json.js");
// lib/rules/no-deprecated-html-elements.ts
/**
* @author Valentin Yushkevich
* See LICENSE file in root directory for full license.
*/
const DEPRECATED_HTML_ELEMENTS = new Set(require_deprecated_html_elements);
var no_deprecated_html_elements_default = {
	meta: {
		type: "problem",
		docs: {
			description: "disallow using deprecated HTML elements",
			categories: void 0,
			url: "https://eslint.vuejs.org/rules/no-deprecated-html-elements.html"
		},
		fixable: null,
		schema: [{
			type: "object",
			properties: { ignores: {
				type: "array",
				items: { type: "string" },
				uniqueItems: true
			} },
			additionalProperties: false
		}],
		messages: { unexpected: "The `<{{name}}>` element is deprecated." }
	},
	create(context) {
		const options = context.options[0] || {};
		const isIgnored = require_regexp.toRegExpGroupMatcher(options.ignores);
		return require_index.default.defineTemplateBodyVisitor(context, { VElement(node) {
			if (!require_index.default.isHtmlElementNode(node) || !DEPRECATED_HTML_ELEMENTS.has(node.rawName) || isIgnored(node.rawName) || require_index.default.hasAttribute(node, "is") || require_index.default.hasDirective(node, "bind", "is") || require_index.default.hasDirective(node, "is")) return;
			context.report({
				node: node.startTag,
				messageId: "unexpected",
				data: { name: node.rawName }
			});
		} });
	}
};
module.exports = no_deprecated_html_elements_default;
