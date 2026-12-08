const require_index = require("../utils/index.js");
// lib/rules/no-boolean-default.ts
/**
* @fileoverview Prevents boolean defaults from being set
* @author Hiroki Osame
*/
function getValueNodeBooleanType(value) {
	if (!value) return null;
	if (value.type === "Identifier" && value.name === "Boolean") return "single";
	if (value.type === "ArrayExpression") {
		const elements = value.elements.filter(require_index.default.isDef);
		if (elements.some((element) => element.type === "Identifier" && element.name === "Boolean")) return elements.length === 1 ? "single" : "multiple";
	}
	return null;
}
/**
* Detects whether given prop node is a Boolean
*/
function getBooleanPropType(prop) {
	const value = require_index.default.skipTSAsExpression(prop.value);
	return getValueNodeBooleanType(value) ?? (value.type === "ObjectExpression" ? getValueNodeBooleanType(require_index.default.findProperty(value, "type")?.value) : null);
}
function getDefaultNode(propDefValue) {
	return require_index.default.findProperty(propDefValue, "default");
}
var no_boolean_default_default = {
	meta: {
		type: "suggestion",
		docs: {
			description: "disallow boolean defaults",
			categories: void 0,
			url: "https://eslint.vuejs.org/rules/no-boolean-default.html"
		},
		fixable: null,
		schema: [{ enum: ["default-false", "no-default"] }],
		messages: {
			noBooleanDefault: "Boolean prop should not set a default (Vue defaults it to false).",
			defaultFalse: "Boolean prop should only be defaulted to false."
		}
	},
	create(context) {
		const booleanType = context.options[0] || "no-default";
		function processProp(prop, otherDefaultProvider) {
			if (prop.type === "object") {
				const propBooleanType = getBooleanPropType(prop);
				if (!propBooleanType) return;
				const isMultipleTypes = propBooleanType === "multiple";
				if (prop.value.type === "ObjectExpression") {
					const defaultNode = getDefaultNode(prop.value);
					if (defaultNode) verifyDefaultExpression(defaultNode.value, isMultipleTypes);
				}
				if (prop.propName != null) for (const defaultNode of otherDefaultProvider(prop.propName)) verifyDefaultExpression(defaultNode, isMultipleTypes);
			} else if (prop.type === "type") {
				if (!prop.types.includes("Boolean")) return;
				const isMultipleTypes = prop.types.length > 1;
				for (const defaultNode of otherDefaultProvider(prop.propName)) verifyDefaultExpression(defaultNode, isMultipleTypes);
			}
		}
		function processProps(props, otherDefaultProvider) {
			for (const prop of props) processProp(prop, otherDefaultProvider);
		}
		function verifyDefaultExpression(defaultNode, isMultipleTypes) {
			if (isMultipleTypes && (defaultNode.type !== "Literal" || typeof defaultNode.value !== "boolean")) return;
			switch (booleanType) {
				case "no-default":
					context.report({
						node: defaultNode,
						messageId: "noBooleanDefault"
					});
					break;
				case "default-false": if (defaultNode.type !== "Literal" || defaultNode.value !== false) context.report({
					node: defaultNode,
					messageId: "defaultFalse"
				});
			}
		}
		return require_index.default.compositingVisitors(require_index.default.executeOnVueComponent(context, (obj) => {
			processProps(require_index.default.getComponentPropsFromOptions(obj), () => []);
		}), require_index.default.defineScriptSetupVisitor(context, { onDefinePropsEnter(node, props) {
			const { props: defaultsByWithDefaults } = require_index.default.getWithDefaultsPropExpressions(context, node);
			const defaultsByAssignmentPatterns = require_index.default.getDefaultPropExpressionsForPropsDestructure(node);
			processProps(props, (propName) => [defaultsByWithDefaults[propName], defaultsByAssignmentPatterns[propName]?.expression].filter(require_index.default.isDef));
		} }));
	}
};
module.exports = no_boolean_default_default;
