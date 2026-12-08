const require_index = require("../utils/index.js");
const require_casing = require("../utils/casing.js");
// lib/rules/component-options-name-casing.ts
/**
* @author Pig Fang
* See LICENSE file in root directory for full license.
*/
function getOptionsComponentName(node) {
	if (node.type === "Identifier") return node.name;
	return require_index.default.isStringLiteral(node) ? require_index.default.getStringLiteralValue(node) : null;
}
function replaceProperty(fixer, sourceCode, property, text, name) {
	if (property.shorthand) return fixer.replaceText(property, `${text}: ${name}`);
	const fixes = [fixer.replaceText(property.key, text)];
	if (property.computed && require_index.default.isStringLiteral(property.key)) fixes.push(fixer.remove(sourceCode.getTokenBefore(property.key)), fixer.remove(sourceCode.getTokenAfter(property.key)));
	return fixes;
}
var component_options_name_casing_default = {
	meta: {
		type: "suggestion",
		docs: {
			description: "enforce the casing of component name in `components` options",
			categories: void 0,
			url: "https://eslint.vuejs.org/rules/component-options-name-casing.html"
		},
		fixable: "code",
		hasSuggestions: true,
		schema: [{ enum: require_casing.allowedCaseOptions }],
		messages: {
			caseNotMatched: "Component name \"{{component}}\" is not {{caseType}}.",
			possibleRenaming: "Rename component name to be in {{caseType}}."
		}
	},
	create(context) {
		const caseType = context.options[0] || "PascalCase";
		const sourceCode = context.sourceCode;
		const canAutoFix = caseType === "PascalCase";
		const checkCase = require_casing.getChecker(caseType);
		const convert = require_casing.getConverter(caseType);
		return require_index.default.executeOnVue(context, (obj) => {
			const node = require_index.default.findProperty(obj, "components");
			if (!node || node.value.type !== "ObjectExpression") return;
			for (const property of node.value.properties) {
				if (property.type !== "Property") continue;
				const name = getOptionsComponentName(property.key);
				if (!name || checkCase(name)) continue;
				context.report({
					node: property.key,
					messageId: "caseNotMatched",
					data: {
						component: name,
						caseType
					},
					fix: canAutoFix ? (fixer) => {
						const converted = convert(name);
						return replaceProperty(fixer, sourceCode, property, converted, name);
					} : void 0,
					suggest: canAutoFix ? void 0 : [{
						messageId: "possibleRenaming",
						data: { caseType },
						fix: (fixer) => {
							const converted = convert(name);
							return replaceProperty(fixer, sourceCode, property, caseType === "kebab-case" ? `'${converted}'` : converted, name);
						}
					}]
				});
			}
		});
	}
};
module.exports = component_options_name_casing_default;
