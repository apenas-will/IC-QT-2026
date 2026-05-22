OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
gate mcphase_135045817162384(param0) q0,q1 { cp(3*pi/2) q0,q1; }
qreg q[4];
cx q[2],q[1];
cx q[1],q[0];
mcphase(pi/4) q[3],q[1];
h q[3];
mcphase_135045817162384(3*pi/2) q[0],q[3];
cx q[1],q[0];
h q[3];
csx q[0],q[3];
csx q[1],q[3];
cx q[2],q[1];
